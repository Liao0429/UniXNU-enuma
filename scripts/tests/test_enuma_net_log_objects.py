#!/usr/bin/env python3
"""Unit tests for profiles/enuma/net-log-objects.py source transforms."""

import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "profiles/enuma/net-log-objects.py"
SPEC = importlib.util.spec_from_file_location("enuma_net_log_objects", MOD_PATH)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class TestEnumaNetLogObjects(unittest.TestCase):
    def test_stage_tcp_log(self):
        sample = (
            "#if (DEVELOPMENT || DEBUG)\n"
            "#define TCP_LOG_ENABLE_DEFAULT \\\n"
            "    (TLEF_CONNECTION | TLEF_DST_LOCAL | TLEF_DST_GW | \\\n"
            "    TLEF_DROP_NECP | TLEF_DROP_PCB | TLEF_DROP_PKT | \\\n"
            "    TLEF_SYN_RXMT)\n"
            "#else /* (DEVELOPMENT || DEBUG) */\n"
            "#define TCP_LOG_ENABLE_DEFAULT 0\n"
            "#endif /* (DEVELOPMENT || DEBUG) */\n"
            "uint32_t tcp_log_enable_flags = TCP_LOG_ENABLE_DEFAULT;\n"
            "#if (DEVELOPMENT || DEBUG)\n"
            "#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT (0xfffffffe & ~BIT(IFNET_FAMILY_LOOPBACK))\n"
            "#else /* (DEVELOPMENT || DEBUG) */\n"
            "#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT 0\n"
            "#endif /* (DEVELOPMENT || DEBUG) */\n"
        )
        out = MOD.stage_tcp_log(sample)
        self.assertIn("#define TCP_LOG_ENABLE_DEFAULT 0", out)
        self.assertIn("#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT 0", out)
        self.assertNotIn("TLEF_CONNECTION", out)
        self.assertIn("tcp_log_enable_flags = TCP_LOG_ENABLE_DEFAULT;", out)

    def test_stage_udp_log(self):
        sample = (
            "#if (DEVELOPMENT || DEBUG)\n"
            "#define UDP_LOG_ENABLE_DEFAULT \\\n"
            "    (ULEF_CONNECTION | ULEF_DST_LOCAL | ULEF_DST_GW)\n"
            "#else /* (DEVELOPMENT || DEBUG) */\n"
            "#define UDP_LOG_ENABLE_DEFAULT 0\n"
            "#endif /* (DEVELOPMENT || DEBUG) */\n"
            "uint32_t udp_log_enable_flags = UDP_LOG_ENABLE_DEFAULT;\n"
        )
        out = MOD.stage_udp_log(sample)
        self.assertIn("#define UDP_LOG_ENABLE_DEFAULT 0", out)
        self.assertNotIn("ULEF_CONNECTION", out)
        self.assertIn("udp_log_enable_flags = UDP_LOG_ENABLE_DEFAULT;", out)

    def test_stage_uipc_socket(self):
        sample = (
            "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
            "\t\t\t\t\tprintf(\"connect() - failed necp_set_socket_domain_attributes\");\n"
            "\t\t\t\t}\n"
            "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
            "\t\t\t\t\tprintf(\"connectx() - failed necp_set_socket_domain_attributes\");\n"
            "\t\t\t\t}\n"
        )
        out = MOD.stage_uipc_socket(sample)
        self.assertNotIn("printf(", out)
        self.assertEqual(out.count("(void)0;"), 2)

    def test_no_extra_wno_flags(self):
        self.assertNotIn("-Wno-", MOD_PATH.read_text())


if __name__ == "__main__":
    unittest.main()
