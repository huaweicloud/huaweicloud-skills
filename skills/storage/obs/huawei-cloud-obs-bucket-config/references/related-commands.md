# Related Commands — OBS Bucket Config Skill

Operation-to-SDK-method mapping (esdk-obs-python 3.25.x, `from obs import ObsClient`).

| Operation | SDK Method | Notes |
|-----------|-----------|-------|
| get-storage-policy | `getBucketStoragePolicy(bucketName)` | `resp.body` → storage class string |
| set-storage-policy | `setBucketStoragePolicy(bucketName, storageClass)` | STANDARD / WARM / COLD |
| get-quota | `getBucketQuota(bucketName)` | `resp.body` → bytes |
| set-quota | `setBucketQuota(bucketName, quota)` | 0 = unlimited |
| get-tagging | `getBucketTagging(bucketName)` | `resp.body.tagInfo.tags` |
| set-tagging | `setBucketTagging(bucketName, tagInfo)` | `TagInfo(tags=[Tag(key, value)])` |
| delete-tagging | `deleteBucketTagging(bucketName)` | |
| get-logging | `getBucketLogging(bucketName)` | `resp.body.targetBucket` / `targetPrefix` |
| set-logging | `setBucketLogging(bucketName, status)` | `BucketLoggingStatus(targetBucket, targetPrefix)`; grants LogDelivery WRITE+READ_ACP on target first |
| get-encryption | `getBucketEncryption(bucketName)` | `resp.body.algorithm` / `kmsKeyId` |
| set-encryption | `setBucketEncryption(bucketName, encryption, key=None)` | `key` (KMS key ID) is OPTIONAL — omit it to use the account default KMS key; `encryption` = `kms` or `AES256` (upper case) |
| delete-encryption | `deleteBucketEncryption(bucketName)` | |
| get-cors | `getBucketCors(bucketName)` | `resp.body.corsRules` |
| set-cors | `setBucketCors(bucketName, corsRules)` | `[CorsRule(...)]` |
| delete-cors | `deleteBucketCors(bucketName)` | |
| get-notification | `getBucketNotification(bucketName)` | `resp.body.topicConfigurations` / `functionGraphConfigurations` |
| set-notification | `setBucketNotification(bucketName, notification)` | `NotificationConfiguration(topicConfigurations=[TopicConfiguration(...)], functionGraphConfigurations=[...])` |
| get-custom-domain | `getBucketCustomDomain(bucketName)` | `resp.body.domains` |
| set-custom-domain | `setBucketCustomDomain(bucketName, domain)` | |
| delete-custom-domain | `deleteBucketCustomDomain(bucketName, domain)` | |
| get-replication | `getBucketReplication(bucketName)` | `resp.body.rules` |
| set-replication | `setBucketReplication(bucketName, replication)` | `ReplicationConfiguration(rules=[ReplicationRule(...)])` |
| delete-replication | `deleteBucketReplication(bucketName)` | |
| list-inventory | `listBucketInventory(bucketName)` | `resp.body.inventoryList` |
| get-inventory | `getBucketInventory(bucketName, inventoryId)` | |
| set-inventory | `putBucketInventory(bucketName, inventory)` | `InventoryConfiguration(...)` |
| delete-inventory | `deleteBucketInventory(bucketName, inventoryId)` | |
| get-acl | `getBucketAcl(bucketName)` | read-only |
| get-policy | `getBucketPolicy(bucketName)` | read-only; 404 = no policy |
| get-versioning | `getBucketVersioningConfiguration(bucketName)` | read-only; alias of `getBucketVersioning` |

## Refused (never called)

| Operation | Refusal Reason |
|-----------|----------------|
| setBucketAcl / setBucketPolicy / setBucketVersioningConfiguration | permission mutation out of scope |
| setBucketLifecycle / getBucketLifecycle / deleteBucketLifecycle | lifecycle is owned by the dedicated lifecycle skill in this repository |