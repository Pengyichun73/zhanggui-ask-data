from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


RESULT_VERSION = "analytics-result.v1"
BLOCK_VERSION = "analytics-blocks.v1"


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResultScope(ContractModel):
    domain: Literal["zg_dw"] = "zg_dw"
    factGrain: str
    timeBasis: str
    whereSql: str | None
    joinsSql: list[str]
    groupBySql: list[str]
    orderBySql: list[str]
    limitSql: str | None
    databaseDate: str | None
    sessionTimeZone: str | None
    systemTimeZone: str | None


class ResultColumn(ContractModel):
    key: str
    label: str
    dataType: Literal["category", "integer", "decimal", "float"]
    precision: Literal["not_applicable", "exact", "approximate"]
    unit: str | None
    metricId: str | None


class ResultDataset(ContractModel):
    schemaVersion: Literal["analytics-blocks.v1"] = BLOCK_VERSION
    policyVersion: Literal["analytics-semantics.v1"]
    columns: list[ResultColumn] = Field(min_length=1, max_length=6)
    rows: list[dict[str, str | None]] = Field(min_length=1, max_length=5000)
    scope: ResultScope
    truncated: bool
    returnedRows: int = Field(ge=1)


class MetricBlock(ContractModel):
    type: Literal["metric"] = "metric"
    schemaVersion: Literal["analytics-blocks.v1"] = BLOCK_VERSION
    tableId: str
    columnKey: str
    rowIndex: Literal[0] = 0
    metricId: str


class ChartSeries(ContractModel):
    columnKey: str
    metricId: str


class ChartBlock(ContractModel):
    type: Literal["chart"] = "chart"
    schemaVersion: Literal["analytics-blocks.v1"] = BLOCK_VERSION
    tableId: str
    kind: Literal["bar"] = "bar"
    xKey: str
    series: list[ChartSeries] = Field(min_length=1, max_length=1)
