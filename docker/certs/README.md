Leave this folder empty on an ordinary network.

If a company proxy or virus scanner replaces TLS certificates, the image build stops with a certificate error. Ask your administrator for the proxy's root certificate in PEM format, save it here with the ending `.crt`, and build again. It is added to the trusted roots of the image; certificate checks stay on. Certificates in this folder are ignored by Git.
