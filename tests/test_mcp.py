"""MCP server (lc_checker/mcp.py): the JSON-RPC handshake and each tool, over a real stdio subprocess."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

EX = Path(__file__).resolve().parent.parent / "examples"


class Mcp(unittest.TestCase):
    def test_stdio_session(self):
        pres = sorted((EX / "lead-silver-ore").glob("*.txt"))
        mt700 = pres[0].read_text()
        amends = [p.read_text() for p in sorted((EX / "lead-silver-ore-amendments").glob("*.txt"))]
        calls = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "review_lc_draft", "arguments": {"mt700": (EX / "lead-silver-ore-draft" / "00_mt700_draft.txt").read_text()}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "apply_amendments", "arguments": {"mt700": mt700, "amendments": amends}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "check_presentation", "arguments": {
                "mt700": mt700, "documents": [{"name": p.name, "content": p.read_text()} for p in pres[1:]]}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "check_presentation", "arguments": {"mt700": mt700}}},
        ]
        out = subprocess.run([sys.executable, "-m", "lc_checker.mcp"], input="\n".join(map(json.dumps, calls)) + "\n",
                             capture_output=True, text=True, cwd=EX.parent, timeout=30).stdout
        r = {m["id"]: m for m in map(json.loads, out.splitlines())}
        self.assertEqual(sorted(r), [1, 2, 3, 4, 5, 6])
        self.assertEqual([t["name"] for t in r[2]["result"]["tools"]], ["review_lc_draft", "apply_amendments", "check_presentation"])
        self.assertRegex(r[2]["result"]["tools"][2]["description"], r"in full, with its title and its signature line")
        body = lambda i: json.loads(r[i]["result"]["content"][0]["text"])
        self.assertEqual(body(3)["verdict"], "DO NOT ACCEPT AS DRAFTED")
        self.assertEqual([x["status"] for x in body(4)["log"]], ["accepted", "pending", "rejected"])
        self.assertEqual(body(5)["counts"]["discrepancy"], 4)
        self.assertEqual(r[6]["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
