"""Stands in for Copilot CLI. FAKE_MODE picks the behaviour."""
import json
import os
import pathlib
import re
import sys

agent, prompt = sys.argv[1:3]
mode = os.environ.get("FAKE_MODE", "clean")
pathlib.Path(os.environ["FAKE_LOG"]).open("a").write(
    json.dumps({"agent": agent, "files": sorted(p.as_posix() for p in pathlib.Path(".").rglob("*") if p.is_file())}) + "\n")

if mode == "garbage":
    print("Looks good to me!")
elif agent == "adr-drift-judge":
    ids = re.findall(r"ADR-\d+-R\d+", prompt)
    out = [{"rule_id": i, "status": "compliant", "reason": "ok"} for i in ids]
    if mode in ("violation", "critic_fails", "made_up") and "ADR-013-R2" in ids:
        path = "src/main/java/com/acme/customer/service/CustomerService.java"
        lines = pathlib.Path("code", path).read_text().splitlines()
        n = next(i for i, text in enumerate(lines, 1) if "log.info" in text)
        evidence = lines[n - 1].strip() if mode != "made_up" else 'log.info("password " + password);'
        out = [x for x in out if x["rule_id"] != "ADR-013-R2"]
        out.append({"rule_id": "ADR-013-R2", "status": "violation", "file": "code/" + path, "line": n,
                    "evidence": evidence, "reason": "Logs personal data", "suggested_fix": "Log the id"})
    print("Here is my review:\n```json\n" + json.dumps({"evaluations": out}) + "\n```")
elif mode == "critic_fails":
    sys.exit(1)
else:
    items = json.loads(pathlib.Path("judge-findings.json").read_text())["evaluations"]
    print(json.dumps({"verdicts": [{**{k: v.get(k) for k in ("rule_id", "file", "line")}, "verdict": "confirmed",
                                    "note": "checked"} for v in items]}))
