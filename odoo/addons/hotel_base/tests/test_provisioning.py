import importlib.util
import os

from odoo.tests import TransactionCase, tagged

# The scripts folder is mounted here in the Odoo container (infra/docker-compose.dev.yml).
SCRIPTS_DIR = os.environ.get("HOTEL_SCRIPTS_DIR", "/mnt/scripts")


def _load_provision_module():
    path = os.path.join(SCRIPTS_DIR, "provision_tenant.py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("hotel_provision_tenant", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged("post_install", "-at_install")
class TestProvisioning(TransactionCase):

    def test_template_admin_is_owner(self):
        admin = self.env.ref("base.user_admin")
        self.assertTrue(admin.has_group("hotel_base.group_hotel_owner"))

    def test_provisioning_keeps_owner_group(self):
        provision = _load_provision_module()
        if provision is None:
            self.skipTest(f"provision_tenant.py not found in {SCRIPTS_DIR}")
        admin = provision.configure_tenant(
            self.env,
            company="Provisioned Hotel",
            admin_login="owner@provisioned.et",
            admin_password="Provisioned2026!",
            admin_name="Hotel Owner",
        )
        self.assertEqual(admin, self.env.ref("base.user_admin"))
        self.assertEqual(admin.login, "owner@provisioned.et")
        self.assertEqual(self.env.company.currency_id.name, "ETB")
        self.assertTrue(admin.has_group("hotel_base.group_hotel_owner"))

    def test_provisioning_restores_missing_owner_group(self):
        provision = _load_provision_module()
        if provision is None:
            self.skipTest(f"provision_tenant.py not found in {SCRIPTS_DIR}")
        owner = self.env.ref("hotel_base.group_hotel_owner")
        admin = self.env.ref("base.user_admin")
        owner.write({"user_ids": [(3, admin.id)]})
        self.assertFalse(admin.has_group("hotel_base.group_hotel_owner"))
        provision.configure_tenant(self.env, "Provisioned Hotel", "owner@provisioned.et", "Provisioned2026!")
        self.assertTrue(admin.has_group("hotel_base.group_hotel_owner"))
