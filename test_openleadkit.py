import csv
import tempfile
import unittest
from pathlib import Path
import openleadkit as kit

class LeadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.conn = kit.connect(self.root / "test.sqlite3")
    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()
    def load(self, rows):
        path = self.root / "input.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["name","email","phone"])
            writer.writerows(rows)
        return kit.import_csv(self.conn, path)
    def sample(self):
        self.load([["Example Cafe","sample@example.com","+12025550123"]])
    def test_normalization(self):
        self.assertEqual(kit.normalize_email(" SALES@Example.com "),"sales@example.com")
        self.assertEqual(kit.normalize_phone("+1 (202) 555-0123"),"+12025550123")
    def test_import_reject_and_duplicate(self):
        r = self.load([["A","a@example.com",""],["A duplicate","A@EXAMPLE.COM",""],["No","bad",""],["No contact","",""]])
        self.assertEqual((r["inserted"],r["duplicates"],r["rejected"]),(1,1,2))
        self.assertEqual(kit.summary(self.conn,"2030-01-01")["unknown"],1)
    def test_conflicting_contacts(self):
        self.load([["A","a@example.com",""],["B","b@example.com","+12025550123"]])
        r = self.load([["Conflict","a@example.com","+12025550123"]])
        self.assertEqual(r["rejected"],1)
    def test_unknown_cannot_schedule(self):
        self.sample()
        with self.assertRaisesRegex(ValueError,"consent"):
            kit.schedule(self.conn,1,"2027-01-01")
    def test_grant_schedule_and_withdraw(self):
        self.sample()
        kit.record_consent(self.conn,1,"granted","Customer requested follow-up in person")
        kit.schedule(self.conn,1,"2027-01-01")
        self.assertEqual(len(kit.due(self.conn,"2027-01-01")),1)
        self.assertEqual(len(kit.due(self.conn,"2026-12-31")),0)
        kit.record_consent(self.conn,1,"withdrawn","Customer opted out")
        self.assertEqual(kit.due(self.conn,"2027-01-01"),[])
        self.assertIsNone(kit.get_lead(self.conn,1)["follow_up"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM consent_events").fetchone()[0],2)
    def test_import_does_not_reset_consent(self):
        self.sample()
        kit.record_consent(self.conn,1,"withdrawn","Customer opted out")
        self.sample()
        self.assertEqual(kit.get_lead(self.conn,1)["consent"],"withdrawn")
    def test_erase_cascades(self):
        self.sample()
        kit.record_consent(self.conn,1,"granted","Customer requested follow-up")
        kit.erase(self.conn,1)
        self.assertEqual(kit.summary(self.conn,"2030-01-01")["total"],0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM consent_events").fetchone()[0],0)
    def test_bad_date_and_missing_lead(self):
        self.sample()
        with self.assertRaises(ValueError): kit.schedule(self.conn,1,"2027-13-01")
        with self.assertRaises(ValueError): kit.record_consent(self.conn,99,"granted","Requested")
    def test_summary(self):
        self.load([["A","a@example.com",""],["B","b@example.com",""]])
        kit.record_consent(self.conn,2,"granted","Requested")
        kit.schedule(self.conn,2,"2027-01-01")
        self.assertEqual(kit.summary(self.conn,"2027-01-01"),{"total":2,"unknown":1,"granted":1,"withdrawn":0,"due":1})

if __name__ == "__main__":
    unittest.main()
