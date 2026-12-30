# Security

| Area | What is done |
|---|---|
| Network | The server listens on 127.0.0.1 only. Requests from other web origins are refused |
| Sign-in | Off by default for one user on one computer. Setting any of three tokens turns on roles: administrator, operator, researcher. Everyone signed in can read. There are no passwords or accounts |
| Secrets | Only in environment variables. The inverter token is never sent to the browser, logged or stored; status pages use a one-way fingerprint |
| Outside calls | Only to listed hosts over HTTPS. `SOLARTRUST_OFFLINE=1` refuses all of them |
| Uploads | Size limits; ZIP files are checked for path tricks and unpacked size; cells that start a formula are neutralized in exports |
| Database | Parameterized queries only; foreign keys on |
| Models | Only files that this program wrote and whose checksum matches the register are opened. A changed file is refused |
| Copilot | Fixed tools with fixed arguments. It cannot run SQL, Python or commands. An optional local language model may only reword an answer; new numbers are rejected |
| Records | Changes are written to an audit log with role, action and result, without contents |

**Before opening it to a network:** set the tokens, put it behind HTTPS, and restrict access. It has not been tested by a security specialist and has no limit on sign-in attempts.

**Certificates in Docker:** see `docker/certs/README.md`. Certificate checks are never switched off.
