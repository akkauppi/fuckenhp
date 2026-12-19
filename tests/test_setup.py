import unittest
from unittest.mock import patch, Mock
import xml.etree.ElementTree as ET
import setup


class SetupTests(unittest.TestCase):
    def test_passphrase_encoding(self):
        root = ET.fromstring(setup.xml_body("Café", "secret123"))
        fields = {setup.tag(e): e.text for e in root.iter()}
        self.assertEqual(bytes.fromhex(fields["SSID"]).decode(), "Café")
        self.assertEqual(bytes.fromhex(fields["PassPhrase"]).decode(), "secret123")

    def test_discovered_profile(self):
        tree = b"<Discovery><Feature><ResourceType>hpLedmIoMgmt</ResourceType><ResourceURI>/IoMgmt/IoConfig</ResourceURI></Feature></Discovery>"
        manifest = b"""<Root><ResourceMap><ResourceLink><ResourceURI>/IoMgmt</ResourceURI></ResourceLink>
        <ResourceNode><ResourceLink><ResourceURI>/Adapters/Wifi1</ResourceURI></ResourceLink>
        <ResourceType><IoMgmtResourceType>WifiAdapter</IoMgmtResourceType></ResourceType>
        <ResourceMap><ResourceNode><ResourceLink><ResourceURI>/Profiles/2</ResourceURI></ResourceLink>
        <ResourceType><IoMgmtResourceType>Profile</IoMgmtResourceType></ResourceType>
        </ResourceNode></ResourceMap></ResourceNode></ResourceMap></Root>"""
        with patch("setup.query", side_effect=[(200, tree), (200, manifest)]):
            self.assertEqual(setup.profile_path(object()), "/IoMgmt/Adapters/Wifi1/Profiles/2")

    def test_restore_when_connect_fails(self):
        network = Mock()
        network.connect.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            setup.configure(network, "Home", "password", "", lambda _: None)
        network.restore.assert_called_once()

    def test_configure_success_and_restore(self):
        network = Mock()
        with patch("setup.profile_path", return_value="/profile"), patch("setup.opener"), patch(
            "setup.query", side_effect=[(200, b"<Profile><WifiProfile/></Profile>"), (200, b"")]
        ) as query:
            setup.configure(network, "Home", "password", "12345678", lambda _: None)
        network.restore.assert_called_once()
        self.assertEqual(query.call_count, 2)


if __name__ == "__main__":
    unittest.main()
