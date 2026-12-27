"""Run with: python -m unittest"""

import contextlib
import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import aws_audit as a


def cluster(version="1.36", public=False, cidrs=()):
    return {
        "name": "c",
        "version": version,
        "resourcesVpcConfig": {"endpointPublicAccess": public, "publicAccessCidrs": list(cidrs)},
    }


def group(protocol, cidr, start=None, end=None):
    rule = {"IpProtocol": protocol, "IpRanges": [{"CidrIp": cidr}]}
    if start is not None:
        rule |= {"FromPort": start, "ToPort": end}
    return {"GroupId": "sg-1", "GroupName": "g", "IpPermissions": [rule]}


class Checks(unittest.TestCase):
    def names(self, findings):
        return [f.check for f in findings]

    def test_cluster(self):
        status = {"1.36": "STANDARD_SUPPORT", "1.33": "EXTENDED_SUPPORT"}
        self.assertEqual(self.names(a.check_cluster(cluster(), status)), [])
        self.assertEqual(self.names(a.check_cluster(cluster("1.33"), status)), ["eks-version"])
        self.assertEqual(self.names(a.check_cluster(cluster("1.29"), status)), ["eks-version"])
        self.assertEqual(self.names(a.check_cluster(cluster(public=True, cidrs=["198.51.100.7/32"]), status)), [])
        self.assertEqual(
            self.names(a.check_cluster(cluster(public=True, cidrs=["0.0.0.0/0"]), status)), ["eks-public-endpoint"]
        )

    def test_security_group(self):
        flagged = [group("-1", "0.0.0.0/0"), group("tcp", "0.0.0.0/0", 22, 22), group("tcp", "0.0.0.0/0", 0, 65535)]
        clean = [group("tcp", "0.0.0.0/0", 443, 443), group("tcp", "10.0.0.0/8", 22, 22), group("icmp", "0.0.0.0/0", -1, -1)]
        for g in flagged:
            self.assertEqual(len(list(a.check_security_group(g))), 1, g)
        for g in clean:
            self.assertEqual(list(a.check_security_group(g)), [], g)

    def test_policy_accepts_scalars_and_lists(self):
        def doc(effect, action, resource):
            return {"Effect": effect, "Action": action, "Resource": resource}

        # The second one is the policy this repository used to ship.
        for statement in (doc("Allow", "*", "*"), [doc("Allow", ["s3:ListAllMyBuckets", "*"], "*")]):
            self.assertEqual(self.names(a.check_policy("p", {"Statement": statement})), ["iam-wildcard"])
        for statement in (doc("Deny", "*", "*"), doc("Allow", "s3:*", "*"), doc("Allow", "*", "arn:aws:s3:::b")):
            self.assertEqual(self.names(a.check_policy("p", {"Statement": statement})), [])

    def test_access_key(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def key(days, status="Active"):
            return {"UserName": "u", "AccessKeyId": "AKIAEXAMPLE1234", "Status": status, "CreateDate": now - timedelta(days)}

        self.assertEqual(list(a.check_access_key(key(90), now, 90)), [])
        self.assertEqual(list(a.check_access_key(key(400, "Inactive"), now, 90)), [])
        (finding,) = a.check_access_key(key(91), now, 90)
        self.assertNotIn("AKIAEXAMPLE", finding.resource)


class ExitCode(unittest.TestCase):
    def run_main(self, audits, *argv):
        with mock.patch.object(a, "AUDITS", audits), contextlib.redirect_stdout(io.StringIO()):
            return a.main(list(argv))

    def test_exit_codes(self):
        def clean(_session, _args):
            return []

        def low(_session, _args):
            return [a.Finding("low", "c", "r", "d")]

        def denied(_session, _args):
            raise a.ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "Op")

        self.assertEqual(self.run_main([clean]), 0)
        self.assertEqual(self.run_main([low]), 1)
        self.assertEqual(self.run_main([low], "--fail-on", "high", "--format", "json"), 0)
        self.assertEqual(self.run_main([clean, denied]), 2)


if __name__ == "__main__":
    unittest.main()
