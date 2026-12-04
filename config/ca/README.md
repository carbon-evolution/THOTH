# Extra intermediate certificates

Some sites send only their own certificate and leave out the intermediate CA, so a browser (which fetches the
missing piece itself) opens them but Python cannot verify them. Each `.pem` file here is such an intermediate,
added to THOTH's verification store **in addition to** the system roots. Verification stays on: a chain still has
to end at a trusted system root.

Add one only after checking it: download it from the AIA "CA Issuers" URL in the site's certificate, then
`openssl verify -untrusted <intermediate.pem> <leaf.pem>` must print OK against the system roots.
Record its subject, issuer, expiry and SHA-256 fingerprint in comments at the top of the file.
