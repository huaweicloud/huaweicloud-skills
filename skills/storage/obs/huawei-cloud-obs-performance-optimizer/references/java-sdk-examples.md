# Java SDK Examples for OBS and CES

## OBS Java SDK — List Objects

```java
import com.obs.services.ObsClient;
import com.obs.services.model.ListObjectsRequest;
import com.obs.services.model.ObjectListing;
import com.obs.services.model.ObsObject;

import java.io.IOException;
import java.util.Properties;

public class ObsNamingPatternAnalysis {

    public static void main(String[] args) {
        // Load credentials from environment
        String ak = System.getenv("HW_ACCESS_KEY");
        String sk = System.getenv("HW_SECRET_KEY");
        String endpoint = "https://obs.cn-north-4.myhuaweicloud.com";

        ObsClient obsClient = new ObsClient(ak, sk, endpoint);

        String bucketName = args.length > 0 ? args[0] : "my-bucket";
        int sampleSize = 5000;
        int collected = 0;
        String marker = null;

        try {
            while (collected < sampleSize) {
                ListObjectsRequest request = new ListObjectsRequest(bucketName);
                request.setMaxKeys(1000);
                request.setMarker(marker);

                ObjectListing result = obsClient.listObjects(request);

                for (ObsObject obj : result.getObjects()) {
                    String key = obj.getObjectKey();
                    String storageClass = obj.getMetadata().getObjectStorageClass() != null
                        ? obj.getMetadata().getObjectStorageClass().getCode() : "STANDARD";
                    long size = obj.getMetadata().getContentLength();

                    System.out.printf("Key: %s, Size: %d, StorageClass: %s%n",
                        key, size, storageClass);
                    collected++;
                    if (collected >= sampleSize) break;
                }

                if (!result.isTruncated() || collected >= sampleSize) {
                    break;
                }
                marker = result.getNextMarker();
            }

            System.out.printf("Total sampled: %d%n", collected);

        } catch (Exception e) {
            e.printStackTrace();
        } finally {
            try {
                obsClient.close();
            } catch (IOException e) {
                // ignore
            }
        }
    }
}
```

## CES Java SDK — Show Metric Data

```java
import com.huaweicloud.sdk.core.auth.BasicCredentials;
import com.huaweicloud.sdk.core.region.Region;
import com.huaweicloud.sdk.ces.v1.CesClient;
import com.huaweicloud.sdk.ces.v1.model.ShowMetricDataRequest;
import com.huaweicloud.sdk.ces.v1.model.ShowMetricDataResponse;
import com.huaweicloud.sdk.ces.v1.model.Datapoint;

import java.util.List;

public class CesQpsAnalysis {

    public static void main(String[] args) {
        String ak = System.getenv("HW_ACCESS_KEY");
        String sk = System.getenv("HW_SECRET_KEY");

        BasicCredentials credentials = new BasicCredentials()
            .withAk(ak)
            .withSk(sk);

        CesClient client = CesClient.newBuilder()
            .withCredential(credentials)
            .withRegion(new Region("cn-north-4", "https://ces.cn-north-4.myhuaweicloud.com"))
            .build();

        String bucketName = args.length > 0 ? args[0] : "my-bucket";

        // Query GET request count for the last 24 hours
        long to = System.currentTimeMillis();
        long from = to - 24 * 60 * 60 * 1000L;

        ShowMetricDataRequest request = new ShowMetricDataRequest()
            .withNamespace("SYS.OBS")
            .withMetricName("get_request_count")
            .withDim0("bucket_name," + bucketName)
            .withFilter(ShowMetricDataRequest.FilterEnum.AVERAGE)
            .withPeriod(3600)  // 1 hour granularity
            .withFrom(from)
            .withTo(to);

        ShowMetricDataResponse response = client.showMetricData(request);

        List<Datapoint> datapoints = response.getDatapoints();
        if (datapoints != null) {
            for (Datapoint dp : datapoints) {
                System.out.printf("Timestamp: %d, Average: %.2f, Max: %.2f, Min: %.2f%n",
                    dp.getTimestamp(),
                    dp.getAverage() != null ? dp.getAverage() : 0.0,
                    dp.getMax() != null ? dp.getMax() : 0.0,
                    dp.getMin() != null ? dp.getMin() : 0.0);
            }
        }

        System.out.printf("Total datapoints: %d%n",
            datapoints != null ? datapoints.size() : 0);
    }
}
```

## Maven Dependencies

```xml
<dependencies>
    <dependency>
        <groupId>com.huaweicloud.sdk</groupId>
        <artifactId>huaweicloudsdkobs</artifactId>
        <version>3.1.223</version>
    </dependency>
    <dependency>
        <groupId>com.huaweicloud.sdk</groupId>
        <artifactId>huaweicloudsdkces</artifactId>
        <version>3.1.223</version>
    </dependency>
    <dependency>
        <groupId>com.huaweicloud.sdk</groupId>
        <artifactId>huaweicloudsdkcore</artifactId>
        <version>3.1.223</version>
    </dependency>
</dependencies>
```

## Notes

- Replace version numbers with the latest available SDK version.
- Always read credentials from environment variables, never hardcode.
- The OBS Java SDK uses a different package (`com.obs.services`) from the Huawei Cloud SDK
  (`com.huaweicloud.sdk`). Both are valid; the OBS-specific SDK provides more OBS features.
- For CES, use the standard Huawei Cloud SDK (`com.huaweicloud.sdk.ces.v1`).