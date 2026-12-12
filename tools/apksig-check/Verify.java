import java.security.Security;
import com.android.apksig.ApkVerifier;

public class Verify {
    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.err.println("usage: Verify <apk> [minSdk] [maxSdk]");
            System.exit(2);
        }
        int min = args.length > 1 ? Integer.parseInt(args[1]) : 21;
        int max = args.length > 2 ? Integer.parseInt(args[2]) : 34;

        Security.addProvider(new PssProvider());
        ApkVerifier.Result result = new ApkVerifier.Builder(new java.io.File(args[0]))
                .setMinCheckedPlatformVersion(min)
                .setMaxCheckedPlatformVersion(max)
                .build()
                .verify();
        System.out.println("apk             = " + args[0]);
        System.out.println("platform range  = API " + min + " .. " + max);
        System.out.println("verified        = " + result.isVerified());
        System.out.println("v1 scheme       = " + result.isVerifiedUsingV1Scheme());
        System.out.println("v2 scheme       = " + result.isVerifiedUsingV2Scheme());
        System.out.println("v3 scheme       = " + result.isVerifiedUsingV3Scheme());
        for (ApkVerifier.IssueWithParams err : result.getErrors()) {
            System.out.println("ERROR: " + err);
        }
        for (ApkVerifier.IssueWithParams warn : result.getWarnings()) {
            System.out.println("WARN: " + warn);
        }
        if (!result.getSignerCertificates().isEmpty()) {
            java.security.cert.X509Certificate cert = result.getSignerCertificates().get(0);
            System.out.println("signer          = " + cert.getSubjectX500Principal());
            System.out.println("sig alg         = " + cert.getSigAlgName());
        }
        System.exit(result.isVerified() ? 0 : 1);
    }
}
