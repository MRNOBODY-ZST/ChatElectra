import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from qualify_release import CASES, bridges, digest, mcu_decisions, qualify, release_identity


class ReleaseIdentity(unittest.TestCase):
    def test_clean_revision_artifact_and_driver_capability_are_independently_bound(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args):
                return subprocess.check_output(["git","-C",str(root),*args], text=True).strip()
            git("init","-q")
            git("config","user.email","test@example.invalid")
            git("config","user.name","fixture")
            ext = root/"extension"
            (ext/"scripts").mkdir(parents=True)
            (root/".gitignore").write_text("extension/build/\n", encoding="utf8")
            pkg = {"name":"ce-test", "version":"0.1", "entry":"./dist/index"}
            for name in ("package.json", "extension.json"):
                (ext/name).write_text(json.dumps(pkg), encoding="utf8")
            driver = ext/"scripts/routing-benchmark.mjs"
            driver.write_text("export const identity = {version:'0.1'};", encoding="utf8")
            git("add",".")
            git("commit","-qm","old package bootstrap")
            old = git("rev-parse","HEAD")
            (ext/"build").mkdir()
            path = ext/"build/ce-test-0.1.eext"
            with ZipFile(path,"w") as archive:
                archive.writestr("extension.json", json.dumps(pkg))
                archive.writestr("dist/index.js","export const x=1;")
            expected = digest(path.read_bytes())
            self.assertFalse(release_identity(root,old,expected)["runtimeDigestRequired"])
            driver.write_text("export const packageSha256 = 'fixture';", encoding="utf8")
            with self.assertRaisesRegex(ValueError,"uncommitted"):
                release_identity(root,old,expected)
            git("add",".")
            git("commit","-qm","record runtime package digest")
            head = git("rev-parse","HEAD")
            self.assertTrue(release_identity(root,head,expected)["runtimeDigestRequired"])
            with self.assertRaisesRegex(ValueError,"revision"):
                release_identity(root,old,expected)
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                release_identity(root,head,"0"*64)

    def test_all_five_loads_must_match_and_older_receipts_have_explicit_scope(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            paths = [f"load-{i}.json" for i in range(5)]
            release = {"version":"0.5.1","runtimeDigestRequired":True,"eextSha256":"d"*64}
            base = {"source":"packaged-entry","host":"4.1.128","version":"0.5.1"}
            def emit(name, row):
                (work/name).write_text(json.dumps({"bridge":row}), encoding="utf8")
            for name in paths:
                emit(name, {**base,"packageSha256":release["eextSha256"]})
            self.assertEqual(len(bridges(work,paths,release)),5)
            emit(paths[-1],base)
            with self.assertRaisesRegex(ValueError,"digest missing"):
                bridges(work,paths,release)
            release["runtimeDigestRequired"] = False
            self.assertNotIn("packageSha256",bridges(work,paths,release)[-1])
            emit(paths[-1],{**base,"packageSha256":"e"*64})
            with self.assertRaisesRegex(ValueError,"digest missing or different"):
                bridges(work,paths,release)
            emit(paths[-1],{**base,"source":"installed"})
            with self.assertRaisesRegex(ValueError,"packaged-entry"):
                bridges(work,paths,release)

    def test_logged_model_choice_must_match_the_candidate_actually_tested(self):
        sample = {"sourceBoardId":"src","layoutBoardId":"layout", "modelDecisions":[
            {"observation":{"sourceBoardId":"src","remaining":[-45,0]},"decision":{"offsetMil":-45,"milliseconds":1}}],
            "candidates":[{"offsetMil":-45,"copyId":"layout","conflicts":[]}]}
        self.assertEqual(mcu_decisions(sample)[0]["selectedOffsetMil"],-45)
        sample["modelDecisions"][0]["decision"]["offsetMil"] = 0
        with self.assertRaisesRegex(ValueError,"tested candidate"):
            mcu_decisions(sample)


class Journal(unittest.TestCase):
    def test_failed_interrupted_and_running_attempts_survive_even_after_success(self):
        with TemporaryDirectory() as tmp:
            runs = Path(tmp)
            con = sqlite3.connect(runs/"runs.sqlite3")
            self.addCleanup(con.close)
            con.execute("CREATE TABLE runs(id,fixture,status,started,finished,report_hash,reason)")
            cases = list(CASES)
            states = [(cases[0],"failed"),(cases[1],"interrupted"),(cases[2],"running"),
                      *((case,"passed") for case in cases)]
            for i, (case,state) in enumerate(states):
                con.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (f"{i:032x}",case,state,str(i),None,None,"logged reason"))
            con.commit()
            with patch("qualify_release.release_identity",return_value={"version":"test"}), patch(
                    "qualify_release.qualify_run", return_value={"packagedEntries":[{"host":"test"}]}):
                result = qualify(runs,runs,"revision","sha")
                self.assertEqual(result["status"],"failed")
                self.assertEqual(len(result["attempts"]),6)
                self.assertEqual(result["journalCounts"],{"failed":1,"interrupted":1,"running":1,"passed":3})
                self.assertEqual(result["verifiedCounts"],dict.fromkeys(cases,1))
                con.execute("DELETE FROM runs WHERE status='failed'")
                con.commit()
                self.assertEqual(qualify(runs,runs,"revision","sha")["status"],"incomplete")
                con.execute("DELETE FROM runs WHERE status!='passed'")
                con.commit()
                self.assertEqual(qualify(runs,runs,"revision","sha")["status"],"passed")
                con.execute("DELETE FROM runs WHERE fixture=?",(cases[0],))
                con.commit()
                self.assertEqual(qualify(runs,runs,"revision","sha")["status"],"incomplete")
            with patch("qualify_release.release_identity",side_effect=ValueError("bad package")):
                invalid = qualify(runs,runs,"revision","sha")
                self.assertEqual((invalid["status"], invalid["releaseError"]),("failed","bad package"))
                self.assertEqual(len(invalid["attempts"]),2)
            con.close()


if __name__ == "__main__":
    unittest.main()
