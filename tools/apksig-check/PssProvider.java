import java.security.*;
import java.security.spec.AlgorithmParameterSpec;

/*
 * Bridge provider for running apksig on a stock JDK: apksig maps v2 algorithm
 * 0x0101 to the Android-only JCA name "SHA256withRSA/PSS"; here that name is
 * aliased onto the JDK's standard RSASSA-PSS (parameters are supplied by
 * apksig itself via setParameter).
 */
public class PssProvider extends Provider {
    public PssProvider() {
        super("DotTreePss", 1.0, "SHA256withRSA/PSS alias to RSASSA-PSS");
        put("Signature.SHA256withRSA/PSS", PssSig.class.getName());
        put("Signature.SHA512withRSA/PSS", PssSig.class.getName());
    }

    public static final class PssSig extends SignatureSpi {
        private final Signature delegate;
        public PssSig() throws NoSuchAlgorithmException {
            delegate = Signature.getInstance("RSASSA-PSS");
        }
        @Override protected void engineInitVerify(PublicKey publicKey)
                throws InvalidKeyException { delegate.initVerify(publicKey); }
        @Override protected void engineInitSign(PrivateKey privateKey)
                throws InvalidKeyException { delegate.initSign(privateKey); }
        @Override protected void engineUpdate(byte b) throws SignatureException {
            delegate.update(b); }
        @Override protected void engineUpdate(byte[] b, int off, int len)
                throws SignatureException { delegate.update(b, off, len); }
        @Override protected byte[] engineSign() throws SignatureException {
            return delegate.sign(); }
        @Override protected boolean engineVerify(byte[] sigBytes)
                throws SignatureException { return delegate.verify(sigBytes); }
        @Override protected void engineSetParameter(AlgorithmParameterSpec params)
                throws InvalidAlgorithmParameterException { delegate.setParameter(params); }
        @Override protected AlgorithmParameters engineGetParameters() {
            return delegate.getParameters(); }
        @Override protected void engineSetParameter(String param, Object value) {
            throw new UnsupportedOperationException(); }
        @Override protected Object engineGetParameter(String param) {
            throw new UnsupportedOperationException(); }
    }
}
