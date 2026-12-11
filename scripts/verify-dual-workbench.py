import argparse
import asyncio
import hashlib
import json
import time
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from pydantic import ValidationError
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.exc import DBAPIError

from zhanggui.admin import proposals
from zhanggui.admin.authorization import ROLE_PERMISSIONS
from zhanggui.admin.models import AdminAuditLog, AdminRoleBinding, AiMutationProposal
from zhanggui.admin.proposal_schemas import CreateProposal, LabelCommand, ResolveProposal
from zhanggui.admin.roles import set_role
from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive
from zhanggui.unified.models import CustomerGrant


async def run(output, real_model):
    token = uuid.uuid4().hex[:12]
    prefix = 'd4-' + token
    owners = {role: 'access:' + hashlib.sha256((prefix + role).encode()).hexdigest()[:48]
        for role in [*ROLE_PERMISSIONS, 'ordinary', 'other']}
    settings = load_settings().model_copy(update={'admin_governance_enabled': True,
        'admin_ai_mutations_enabled': True, 'catalog_management_enabled': True,
        'catalog_admin_origins': 'http://127.0.0.1:5190'})
    assert not settings.knowledge_ingest_enabled, 'Ingestion must remain disabled'
    app = create_app(settings)
    factory = app.state.session_factory
    assert factory is not None and app.state.customer_session_factory is not None
    actor = 'maintenance:' + prefix
    sku_ids = [prefix + '-sku-' + str(index).zfill(2) for index in range(51)]
    product_id = prefix + '-product'
    report = {'run': prefix, 'checks': [], 'timings_ms': [], 'explain': {}, 'real_model': False}
    original_draft = proposals.draft_label

    def check(name, condition=True):
        if not condition:
            raise AssertionError(name)
        report['checks'].append(name)

    async def role_change(role, revoke=False):
        async with factory() as session:
            row = await session.get(AdminRoleBinding, (owners[role], role))
            version = row.version if row else 0
        return await set_role(SimpleNamespace(owner=owners[role], role=role, actor=actor,
            reason='D4 temporary acceptance role', command_id=prefix + '-' + uuid.uuid4().hex,
            expected_version=version, revoke=revoke))

    async def request(client, role, method, path, expected=200, **kwargs):
        app.dependency_overrides[get_owner_id] = lambda: owners[role]
        started = time.perf_counter()
        response = await client.request(method, '/api/v1' + path, **kwargs)
        report['timings_ms'].append({'path': path.split('?')[0], 'status': response.status_code,
            'ms': round((time.perf_counter() - started) * 1000, 1)})
        assert response.status_code == expected, (path, expected, response.status_code, response.text[:500])
        return response.json()

    async def customer_digest():
        digest = hashlib.sha256()
        async with app.state.customer_session_factory() as session:
            names = list(await session.scalars(text('SHOW TABLES')))
            for name in sorted(names):
                assert name.replace('_', '').isalnum()
                rows = (await session.execute(text('SELECT * FROM `' + name + '`'))).all()
                digest.update(json.dumps([name, sorted(repr(tuple(row)) for row in rows)], ensure_ascii=False).encode())
        return digest.hexdigest()

    def customer_readonly(connection, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().split()[0].upper() in {'SELECT', 'SHOW', 'EXPLAIN'}, 'Customer write forbidden'

    event.listen(app.state.customer_engine.sync_engine, 'before_cursor_execute', customer_readonly)
    before_digest = await customer_digest()
    try:
        async with factory() as session, session.begin():
            category = await session.scalar(select(Category.id).order_by(Category.id).limit(1))
            assert category
            session.add(Product(id=product_id, category_id=category, brand='D4 Acceptance', name='Temporary acceptance fixture',
                series=None, description='Temporary isolated acceptance fixture; not manufacturer data'))
            await session.flush()
            session.add_all([Sku(id=identifier, product_id=product_id, model_code='D4-' + str(index), variant_label='before',
                catalog_version=1, source_title='D4 isolated fixture', source_url=None, source_note='Temporary acceptance data')
                for index, identifier in enumerate(sku_ids)])
        for role in ROLE_PERMISSIONS:
            await role_change(role)
        headers = {'origin': 'http://127.0.0.1:5190', 'x-catalog-intent': 'catalog-admin.v1'}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://d4', headers=headers) as client:
            for role in owners:
                access = await request(client, role, 'GET', '/admin/access')
                check('role-access-' + role, set(access['permissions']) == set(ROLE_PERMISSIONS.get(role, ())))
                for path, permission in [('/admin/products', 'catalog.read'), ('/admin/express', 'express.read'),
                        ('/admin/users', 'customers.read'), ('/admin/audit-logs', 'audit.read')]:
                    await request(client, role, 'GET', path, 200 if permission in ROLE_PERMISSIONS.get(role, ()) else 403)
                check('direct-route-permissions-' + role)
            for path in ('/admin/products', '/admin/express', '/admin/users', '/admin/audit-logs'):
                seen, cursor, pages = set(), None, 0
                while True:
                    result = await request(client, 'platform_admin', 'GET', path, params={'limit': 7, **({'cursor': cursor} if cursor else {})})
                    for item in result['items']:
                        key = json.dumps(item, sort_keys=True)
                        check('page-no-duplicate-' + str(len(report['checks'])), key not in seen)
                        seen.add(key)
                    pages += 1
                    cursor = result['next_cursor']
                    if not cursor:
                        break
                    assert pages < 500
                report.setdefault('pagination', {})[path] = {'pages': pages, 'records': len(seen)}
                await request(client, 'platform_admin', 'GET', path, 422, params={'cursor': '!invalid'})
                await request(client, 'platform_admin', 'GET', path, 422, params={'limit': 101})
            first = await request(client, 'platform_admin', 'GET', '/admin/products', params={'limit': 1})
            for params in ({'limit': 2}, {'limit': 1, 'exact': sku_ids[0]}):
                await request(client, 'platform_admin', 'GET', '/admin/products', 422, params={**params, 'cursor': first['next_cursor']})
            await request(client, 'catalog_admin', 'GET', '/admin/products', 422, params={'limit': 1, 'cursor': first['next_cursor']})
            check('cursor-scope-owner-filter-limit')
            from zhanggui.admin.reading import products_page
            async with factory() as session:
                initial = await products_page(session, owners['platform_admin'], None, None, 7)
            boundary = initial['items'][-1]['sku_id']
            before_id, after_id = sku_ids[0] + '-before', boundary + '-after'
            sku_ids.extend([before_id, after_id])
            unread_id = next(identifier for identifier in sku_ids[:51] if identifier > boundary)
            async with factory() as session, session.begin():
                await session.execute(delete(Sku).where(Sku.id.in_([initial['items'][0]['sku_id'], unread_id]), Sku.product_id == product_id))
                session.add_all([Sku(id=identifier, product_id=product_id, model_code='D4-insert', variant_label='before',
                    catalog_version=1, source_title='D4 isolated fixture', source_note='Temporary acceptance data')
                    for identifier in (before_id, after_id)])
            collected = [item['sku_id'] for item in initial['items']]
            cursor = initial['next_cursor']
            while cursor:
                async with factory() as session:
                    result = await products_page(session, owners['platform_admin'], None, cursor, 7)
                collected.extend(item['sku_id'] for item in result['items'])
                cursor = result['next_cursor']
            check('keyset-mutations-no-repeat', len(collected) == len(set(collected)))
            check('keyset-insert-after-visible', after_id in collected)
            check('keyset-insert-before-not-replayed', before_id not in collected)
            check('keyset-deleted-unread-absent', unread_id not in collected)
            async with factory() as session, session.begin():
                await session.execute(delete(Sku).where(Sku.id.in_([before_id, after_id])))
                for index, identifier in enumerate(sku_ids[:51]):
                    if await session.get(Sku, identifier) is None:
                        session.add(Sku(id=identifier, product_id=product_id, model_code='D4-' + str(index), variant_label='before',
                            catalog_version=1, source_title='D4 isolated fixture', source_note='Temporary acceptance data'))
            app.dependency_overrides[get_owner_id] = lambda: owners['platform_admin']
            semaphore = asyncio.Semaphore(4)
            async def concurrent_read(index):
                async with semaphore:
                    started = time.perf_counter()
                    response = await client.get('/api/v1' + ('/admin/products', '/admin/express', '/admin/users', '/admin/audit-logs')[index % 4], params={'limit': 10})
                    assert response.status_code == 200
                    return (time.perf_counter() - started) * 1000
            timings = sorted(await asyncio.gather(*(concurrent_read(index) for index in range(20))))
            report['read_concurrency'] = {'requests': 20, 'concurrency': 4,
                'p50_ms': round(timings[9], 1), 'p95_ms': round(timings[18], 1), 'max_ms': round(timings[-1], 1)}
            check('bounded-concurrent-reads')
            empty = await request(client, 'ordinary', 'GET', '/me/order-lines')
            check('ordinary-no-default-customer', empty['items'] == [])
            async with app.state.customer_session_factory() as session:
                customer = await session.scalar(text('SELECT user_id FROM order_info ORDER BY order_id LIMIT 1'))
            async with factory() as session, session.begin():
                session.add(CustomerGrant(owner_id=owners['ordinary'], source_system='ecs', customer_id=customer, active=True, demo=True))
            orders = await request(client, 'ordinary', 'GET', '/me/order-lines', params={'limit': 1})
            check('granted-personal-order', bool(orders['items']))
            order_id = orders['items'][0]['order_id']
            await request(client, 'ordinary', 'GET', f'/me/orders/{order_id}/logistics')
            await request(client, 'other', 'GET', f'/me/orders/{order_id}/logistics', 404)
            async with factory() as session, session.begin():
                await session.execute(delete(CustomerGrant).where(CustomerGrant.owner_id == owners['ordinary']))
            if orders['next_cursor']:
                await request(client, 'ordinary', 'GET', '/me/order-lines', 422, params={'limit': 1, 'cursor': orders['next_cursor']})
            check('personal-owner-and-revocation')

            payload = {'idempotency_key': prefix + '-real', 'command_type': 'catalog.variant_label.set',
                'variant_label': 'D4 reviewed label', 'sku_ids': sku_ids[:50]}
            if not real_model:
                async def deterministic(settings, value):
                    return LabelCommand(command_type=value.command_type, variant_label=value.variant_label).model_dump()
                proposals.draft_label = deterministic
            started = time.perf_counter()
            proposal = await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', json=payload)
            report['real_model'] = real_model
            report['model_creation_ms'] = round((time.perf_counter() - started) * 1000, 1)
            check('fifty-target-create', proposal['target_count'] == 50 and proposal['status'] == 'pending')
            async def deterministic(settings, value):
                return LabelCommand(command_type=value.command_type, variant_label=value.variant_label).model_dump()
            proposals.draft_label = deterministic
            repeat = await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', json=payload)
            check('create-replay', repeat['id'] == proposal['id'])
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 409, json={**payload, 'variant_label': 'different'})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 422, json={**payload, 'sku_ids': sku_ids})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 422, json={**payload, 'command_type': 'sql.execute'})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 422, json={**payload, 'sql': 'UPDATE catalog_skus SET variant_label=1'})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 422, json={**payload, 'variant_label': 'private@example.com'})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals', 403, json=payload, headers={'origin': 'https://untrusted.invalid'})
            await request(client, 'knowledge_admin', 'POST', '/admin/ai/proposals', 403, json=payload)
            await request(client, 'platform_admin', 'GET', '/admin/ai/proposals/' + proposal['id'], 404)
            check('proposal-boundaries-origin-owner-schema-idempotency')
            resolution = {'idempotency_key': prefix + '-confirm', 'expected_version': proposal['version'],
                'preview_hash': proposal['preview_hash'], 'reviewed': True}
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals/' + proposal['id'] + '/confirm', 422,
                json={**resolution, 'reviewed': False})
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals/' + proposal['id'] + '/confirm', 409,
                json={**resolution, 'preview_hash': '0' * 64})
            service = proposals.ProposalService(factory, settings, owners['catalog_admin'])
            started_draft, release_draft = asyncio.Event(), asyncio.Event()
            async def delayed_draft(settings, value):
                started_draft.set()
                await release_draft.wait()
                return await deterministic(settings, value)
            proposals.draft_label = delayed_draft
            in_flight_key = prefix + '-revoke-in-flight'
            in_flight = asyncio.create_task(service.create(CreateProposal(**{**payload, 'idempotency_key': in_flight_key})))
            await asyncio.wait_for(started_draft.wait(), 10)
            try:
                await role_change('catalog_admin', True)
                release_draft.set()
                try:
                    await in_flight
                except PlatformError as error:
                    check('revoke-during-model-denied', error.status_code == 403)
                else:
                    raise AssertionError('Revoked creator persisted a proposal')
                async with factory() as session:
                    count = await session.scalar(select(func.count()).select_from(AiMutationProposal).where(
                        AiMutationProposal.owner_id == owners['catalog_admin'], AiMutationProposal.idempotency_key == in_flight_key))
                    check('revoke-during-model-no-proposal', count == 0)
            finally:
                release_draft.set()
                await asyncio.gather(in_flight, return_exceptions=True)
                await role_change('catalog_admin')
                proposals.draft_label = deterministic
            confirmed = await asyncio.gather(*[service.resolve(proposal['id'], ResolveProposal(**resolution), 'confirm') for attempt in range(5)])
            check('parallel-confirm-identical-receipts', all(result == confirmed[0] for result in confirmed))
            check('fifty-target-confirm', len(confirmed[0]['result']['changed']) == 50)
            async with factory() as session:
                audit_count = await session.scalar(select(func.count()).select_from(AdminAuditLog).where(
                    AdminAuditLog.target_id == proposal['id'], AdminAuditLog.action == 'admin.ai.confirmed'))
                rows = list(await session.scalars(select(Sku).where(Sku.id.in_(sku_ids[:50]))))
                check('one-success-audit', audit_count == 1)
                check('single-version-increment', all(row.catalog_version == 2 for row in rows))
            await request(client, 'catalog_admin', 'POST', '/admin/ai/proposals/' + proposal['id'] + '/confirm', 409,
                json={**resolution, 'idempotency_key': prefix + '-new-key'})
            recovered = await request(client, 'catalog_admin', 'GET', '/admin/ai/proposals', params={'key': payload['idempotency_key']})
            check('lost-receipt-recovery', recovered['proposal'] == confirmed[0])

            async def fresh(label='next', count=2):
                return await service.create(CreateProposal(idempotency_key=prefix + '-' + uuid.uuid4().hex,
                    command_type='catalog.variant_label.set', variant_label=label, sku_ids=sku_ids[:count]))

            def resolution_for(value):
                return ResolveProposal(idempotency_key=prefix + '-' + uuid.uuid4().hex, expected_version=value['version'],
                    preview_hash=value['preview_hash'], reviewed=True)

            conflict = await fresh()
            async with factory() as session, session.begin():
                await session.execute(update(Sku).where(Sku.id == sku_ids[0]).values(catalog_version=Sku.catalog_version + 1))
            result = await service.resolve(conflict['id'], resolution_for(conflict), 'confirm')
            check('batch-conflict-no-partial-write', result['status'] == 'conflicted' and result['result']['changed'] == [])
            expired = await fresh()
            async with factory() as session, session.begin():
                now = utc_now_naive()
                await session.execute(update(AiMutationProposal).where(AiMutationProposal.id == expired['id']).values(
                    created_at=now - timedelta(minutes=6), expires_at=now - timedelta(seconds=1)))
            result = await service.resolve(expired['id'], resolution_for(expired), 'confirm')
            check('five-minute-expiry', result['status'] == 'expired' and result['result'] is None)
            rejected = await fresh()
            result = await service.resolve(rejected['id'], resolution_for(rejected), 'reject')
            check('reject-without-write', result['status'] == 'rejected' and not result['result']['changed'])
            rollback = await fresh()
            async with factory() as session:
                versions = [(row.id, row.catalog_version, row.variant_label) for row in await session.scalars(select(Sku).where(Sku.id.in_(sku_ids[:2])))]
            def audit_failure(*args, **kwargs):
                raise RuntimeError('D4 injected audit failure')
            try:
                with patch.object(proposals, 'append_audit', audit_failure):
                    await service.resolve(rollback['id'], resolution_for(rollback), 'confirm')
            except RuntimeError:
                pass
            else:
                raise AssertionError('Audit failure was ignored')
            async with factory() as session:
                after = [(row.id, row.catalog_version, row.variant_label) for row in await session.scalars(select(Sku).where(Sku.id.in_(sku_ids[:2])))]
                pending = await session.get(AiMutationProposal, rollback['id'])
                check('audit-failure-entire-transaction-rollback', sorted(after) == sorted(versions) and pending.status == 'pending')

            lock_expiry = await fresh()
            lock_resolution = resolution_for(lock_expiry)
            async with factory() as writer, writer.begin():
                now = utc_now_naive()
                await writer.execute(update(AiMutationProposal).where(AiMutationProposal.id == lock_expiry['id']).values(
                    created_at=now - timedelta(minutes=4), expires_at=now + timedelta(seconds=2)))
            async with factory() as lock, lock.begin():
                await lock.scalar(select(Sku).where(Sku.id == sku_ids[0]).with_for_update())
                waiter = asyncio.create_task(service.resolve(lock_expiry['id'], lock_resolution, 'confirm'))
                await asyncio.sleep(.25)
                check('confirm-waits-for-real-mysql-row-lock', not waiter.done())
                await asyncio.sleep(2.1)
            result = await waiter
            check('expiry-rechecked-after-lock-wait', result['status'] == 'expired')

            revoke = await fresh()
            await role_change('catalog_admin', True)
            try:
                await service.resolve(revoke['id'], resolution_for(revoke), 'confirm')
            except PlatformError as error:
                check('revoked-role-cannot-confirm', error.status_code == 403)
            else:
                raise AssertionError('Revoked role wrote data')
            await request(client, 'catalog_admin', 'GET', '/admin/products', 403)

            async with factory() as session:
                audit_id = await session.scalar(select(AdminAuditLog.id).where(AdminAuditLog.actor_owner_id == actor).limit(1))
            for command in ('UPDATE admin_audit_logs SET action=action WHERE id=:id', 'DELETE FROM admin_audit_logs WHERE id=:id'):
                try:
                    async with factory() as session, session.begin():
                        await session.execute(text(command), {'id': audit_id})
                except DBAPIError as error:
                    check('append-only-' + command.split()[0], error.orig.args[0] == 1644)
                else:
                    raise AssertionError('Audit mutation was allowed')
            async with factory() as session:
                grants = list(await session.scalars(text('SHOW GRANTS')))
                check('runtime-no-ddl', all(not any(privilege in grant.upper() for privilege in ('ALL PRIVILEGES', 'DROP', 'ALTER', 'CREATE', 'TRIGGER', 'GRANT OPTION')) for grant in grants))
                for name in ('admin_role_bindings', 'ai_mutation_proposals', 'admin_audit_logs'):
                    columns = list(await session.scalars(text('SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=:name ORDER BY ORDINAL_POSITION'), {'name': name}))
                    check('schema-' + name, set(columns) == set(AdminRoleBinding.metadata.tables[name].columns.keys()))
                audit = list(await session.scalars(select(AdminAuditLog).where(AdminAuditLog.actor_owner_id.in_([actor, *owners.values()]))))
                check('audit-no-label-or-prompt', all('D4 reviewed label' not in json.dumps(row.summary_json) and 'variant_label' not in json.dumps(row.summary_json) for row in audit))
            queries = {
                'express': 'SELECT ol.order_id,ol.logistics_id FROM order_logistics ol JOIN logistics l ON l.logistics_id=ol.logistics_id ORDER BY ol.order_id,ol.logistics_id LIMIT 51',
                'customers': 'SELECT user_id FROM user_info WHERE user_id > :after ORDER BY user_id LIMIT 51',
                'personal': 'SELECT d.order_detail_id FROM order_info o JOIN order_detail d ON d.order_id=o.order_id WHERE o.user_id=:customer ORDER BY o.order_id,d.order_detail_id LIMIT 51',
            }
            async with app.state.customer_session_factory() as session:
                for name, sql in queries.items():
                    report['explain'][name] = [dict(row) for row in (await session.execute(text('EXPLAIN ' + sql), {'after': '0', 'customer': customer})).mappings()]
            report['customer_hash_unchanged'] = before_digest == await customer_digest()
            check('customer-content-unchanged', report['customer_hash_unchanged'])
    finally:
        proposals.draft_label = original_draft
        for role in ROLE_PERMISSIONS:
            async with factory() as session:
                binding = await session.get(AdminRoleBinding, (owners[role], role))
            if binding and binding.active:
                await role_change(role, True)
        async with factory() as session, session.begin():
            await session.execute(delete(CustomerGrant).where(CustomerGrant.owner_id.in_(list(owners.values()))))
            await session.execute(delete(AiMutationProposal).where(AiMutationProposal.owner_id.in_(list(owners.values()))))
            await session.execute(delete(Sku).where(Sku.id.in_(sku_ids)))
            await session.execute(delete(Product).where(Product.id == product_id))
        report['cleanup'] = 'Temporary products, proposals and customer grants removed; roles revoked; immutable audits retained'
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        for engine in [app.state.engine, app.state.customer_engine, *app.state.analytics_engines.values()]:
            if engine is not None:
                await engine.dispose()
    print(json.dumps({'checks': len(report['checks']), 'real_model': report['real_model'],
        'customer_hash_unchanged': report.get('customer_hash_unchanged'), 'report': output}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Opt-in D4 MySQL acceptance; temporary fixtures and immutable audits are written')
    parser.add_argument('--execute', action='store_true', required=True)
    parser.add_argument('--real-model', action='store_true')
    parser.add_argument('--output', required=True)
    arguments = parser.parse_args()
    asyncio.run(run(arguments.output, arguments.real_model))
