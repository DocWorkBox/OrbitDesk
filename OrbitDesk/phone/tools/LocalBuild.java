import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.*;
import java.security.*;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Collections;

/** Build-time helper for the project's public AIoT development identity only. */
public final class LocalBuild {
    private static String hex(byte[] data) {
        StringBuilder out=new StringBuilder();
        for(byte b:data)out.append(String.format("%02x",b&255));
        return out.toString();
    }
    public static void main(String[] args)throws Exception{
        if(args.length!=4)throw new IllegalArgumentException();
        File unsigned=new File(args[0]),signed=new File(args[1]);
        X509Certificate certificate;
        try(InputStream input=new FileInputStream(args[2])){
            certificate=(X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(input);
        }
        if(!hex(MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded())).equals(args[3]))
            throw new GeneralSecurityException("Development identity changed");
        byte[] material=System.in.readNBytes(12288);
        if(material.length<300 || material.length>=12288)throw new GeneralSecurityException("No signing data");
        PrivateKey signingKey;
        try{signingKey=KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(material));}
        finally{Arrays.fill(material,(byte)0);}
        ApkSigner.SignerConfig cfg=new ApkSigner.SignerConfig.Builder("OrbitLab",signingKey,Collections.singletonList(certificate)).build();
        new ApkSigner.Builder(Collections.singletonList(cfg))
            .setInputApk(unsigned).setOutputApk(signed).setMinSdkVersion(28)
            .setV1SigningEnabled(false).setV2SigningEnabled(true).setV3SigningEnabled(true)
            .setV4SigningEnabled(false).build().sign();
        ApkVerifier.Result result=new ApkVerifier.Builder(signed).build().verify();
        if(!result.isVerified() || !result.isVerifiedUsingV3Scheme() ||
           !result.getSignerCertificates().equals(Collections.singletonList(certificate)))
            throw new GeneralSecurityException("Android verification failed");
        System.out.println("APK signature verified, development identity matches watch");
    }
}
