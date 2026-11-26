"""Static diagram/source contract checks; actual Wokwi execution is manual."""

import json
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[2] / "esp32" / "wokwi"


class WokwiDeviceContractTests(unittest.TestCase):
    def setUp(self):
        self.diagram = json.loads((BASE / "diagram.json").read_text(encoding="utf-8"))
        self.parts = {p["id"]: p for p in self.diagram["parts"]}
        self.edges = {tuple(link[:2]) for link in self.diagram["connections"]}
        self.firmware = (BASE / "sketch.ino").read_text(encoding="utf-8")

    def test_each_part_has_unique_id_and_supported_kind(self):
        ids = [p["id"] for p in self.diagram["parts"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(self.parts["esp32"]["type"], "wokwi-esp32-devkit-v1")
        self.assertEqual(self.parts["waterTemp"]["type"], "wokwi-ds18b20")
        self.assertEqual(self.parts["oled"]["type"], "board-ssd1306")
        self.assertEqual(sum(p["type"] == "wokwi-slide-potentiometer" for p in self.diagram["parts"]), 3)
        self.assertEqual(self.parts["declineButton"]["type"], "wokwi-pushbutton")
        self.assertEqual(self.parts["declineButton"]["attrs"]["bounce"], "0")

    def test_analog_inputs_and_one_wire_i2c_have_correct_wiring(self):
        for pot, pin in (("potDO", "D34"), ("potPH", "D35"), ("potSalinity", "D32")):
            self.assertIn((pot + ":SIG", "esp32:" + pin), self.edges)
            self.assertIn(("esp32:3V3", pot + ":VCC"), self.edges)
            self.assertIn(("esp32:GND.1", pot + ":GND"), self.edges)
        for edge in (("esp32:D4", "waterTemp:DQ"),
                     ("oneWirePullup:1", "waterTemp:DQ"),
                     ("oneWirePullup:2", "esp32:3V3"),
                     ("esp32:D21", "oled:SDA"),
                     ("esp32:D22", "oled:SCL"),
                     ("esp32:D2", "ledResistor:1")):
            self.assertIn(edge, self.edges)
        self.assertEqual(self.parts["oneWirePullup"]["attrs"]["value"], "4700")
        self.assertEqual(self.parts["ledResistor"]["attrs"]["value"], "330")

    def test_firmware_marks_virtual_output_and_http_is_opt_in_only(self):
        for expected in (r'\"simulation\"', "WOKWI-001", "nitra_wokwi_preview_v1", "uptimeMs"):
            self.assertIn(expected, self.firmware)
        self.assertIn("#define NITRA_RELAY_ENABLED 0", self.firmware)
        self.assertIn("#if NITRA_RELAY_ENABLED", self.firmware)
        self.assertIn("http://host.wokwi.internal:8765/telemetry", self.firmware)
        self.assertIn('WiFi.begin("Wokwi-GUEST"', self.firmware)
        self.assertNotIn("NITRA_INGEST_API_KEY", self.firmware)
        self.assertNotIn('"NITRA_SIMULATION_API_KEY"', self.firmware)
        self.assertNotIn("http://localhost:8002", self.firmware)
        self.assertNotIn('\\"recordedAt\\"', self.firmware)
        self.assertNotIn("AeratorCommand", self.firmware)
        self.assertIn("digitalWrite(PIN_DEMO_LED", self.firmware)
        self.assertIn("syntheticDoDecline", self.firmware)
        self.assertIn("PIN_DECLINE_BUTTON", self.firmware)
        self.assertIn("oxygen_decline", self.firmware)

    def test_demo_button_is_pullup_to_ground(self):
        self.assertIn(("esp32:D25", "declineButton:1.l"), self.edges)
        self.assertIn(("declineButton:2.l", "esp32:GND.1"), self.edges)
        self.assertIn("pinMode(PIN_DECLINE_BUTTON, INPUT_PULLUP)", self.firmware)

    def test_physical_concept_has_architecture_and_constraints(self):
        concept = BASE.parent / "physical-concept"
        self.assertTrue((concept / "architecture.svg").is_file())
        instructions = (concept / "README.md").read_text(encoding="utf-8")
        for required in ("DO", "pH", "EC", "calibration", "historical reference material"):
            self.assertIn(required, instructions)
        self.assertIn("No enclosure rating, sensor accuracy or physical assembly has been verified", instructions)
        for target in ("../physical/README.md", "../physical/diagrams/wiring.svg"):
            self.assertIn(f"]({target})", instructions)
            self.assertTrue((concept / target).is_file())

    def test_wiring_references_all_real_part_ids(self):
        for edge in self.diagram["connections"]:
            self.assertEqual(len(edge), 4)
            self.assertIn(edge[0].split(":")[0], self.parts)
            self.assertIn(edge[1].split(":")[0], self.parts)

    def test_required_libraries_declared(self):
        libraries = (BASE / "libraries.txt").read_text(encoding="utf-8")
        for library in ("OneWire", "DallasTemperature", "Adafruit GFX Library", "Adafruit SSD1306"):
            self.assertIn(library, libraries)


if __name__ == "__main__":
    unittest.main()
