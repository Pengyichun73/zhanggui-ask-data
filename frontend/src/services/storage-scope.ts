let accountId = ''
export function setStorageAccount(identifier: string) { accountId = identifier }
export function scopedStorageKey(key: string) { return accountId ? `${key}.account.${accountId}` : key }
