"""巡护续做流程测试：坐标更正与签收批准交错、迟到签到幂等、归线、接续与结束本轮。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.geo import haversine_m
from app.store import store
from app.services.marker import MarkerService
from app.services.patrol_round import (
    CONFIRM_TOLERANCE_M,
    MAX_ACCURACY_M,
    PatrolRoundService,
)

# 旧堤脚（v1）与测绘更正后的新址（v2，下游约90米）
OLD_SITE = (32.625, 117.270833)
NEW_SITE = (32.6241914, 117.270833)


def fresh_db(suffix: str) -> str:
    db_path = tempfile.mktemp(suffix=suffix)
    Path(db_path).unlink(missing_ok=True)
    os.environ["WORKBENCH_DB"] = db_path
    import app.store as sm
    sm.store.path = Path(db_path)
    sm.store.__init__()
    return db_path


class TestPatrolContinuationFlow(unittest.TestCase):
    """主场景：批准与更正交错到达，同一桩只产生一份有效回条。"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = fresh_db("_patrol_flow.sqlite3")
        cls.rounds = PatrolRoundService()
        cls.markers = MarkerService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_seed_waypoints_and_versions(self):
        """路线1挂有界桩1、2；界桩2现行v1在旧堤脚"""
        waypoints = store.get_route_waypoints(1)
        self.assertEqual([w["id"] for w in waypoints], [1, 2])
        marker2 = store.find("marker", 2)
        self.assertEqual(marker2["现行版本"], "v1")
        current = MarkerService.current_version(marker2)
        self.assertEqual((current["纬度"], current["经度"]), OLD_SITE)

    def test_02_start_round_snapshots_navigation(self):
        """开班：按现行版本快照导航目标，签发首桩接续凭据"""
        state, message = self.rounds.start_round(1, "2026-12-01 早班", "张巡护")
        self.assertIsNotNone(state, message)
        self.__class__.round_id = state["班次"]["id"]
        self.assertEqual(state["进度"], {"已核对": 0, "总数": 2})
        self.assertEqual(state["途经点"][0]["导航版本"], "v1")
        self.assertTrue(state["接续凭据"].startswith(f"CRD-{self.round_id}-0-"))
        self.__class__.credential = state["接续凭据"]

    def test_03_restart_resumes_active_round(self):
        """续做：同路线同巡护员再次开班直接恢复，不新建班次"""
        state, message = self.rounds.start_round(1, "2026-12-01 早班", "张巡护")
        self.assertEqual(state["班次"]["id"], self.round_id)
        self.assertIn("恢复", message)

    def test_04_confirm_rejects_wrong_credential(self):
        """接续凭据与已同步记录不一致时拒绝确认"""
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 1, "CRD-伪造", *OLD_SITE, 10.0
        )
        self.assertIsNone(receipt)
        self.assertIn("不一致", message)

    def test_05_confirm_rejects_low_accuracy(self):
        """低精度定位不能跳过现场确认"""
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 1, self.credential, 32.636667, 117.263333, MAX_ACCURACY_M + 30
        )
        self.assertIsNone(receipt)
        self.assertIn("精度", message)
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 1, self.credential, 32.636667, 117.263333, None
        )
        self.assertIsNone(receipt)
        self.assertIn("精度", message)

    def test_06_confirm_rejects_wrong_position(self):
        """实际走到的位置与界桩坐标偏差过大时拒绝"""
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 1, self.credential, 32.60, 117.25, 10.0
        )
        self.assertIsNone(receipt)
        self.assertIn("偏差", message)

    def test_07_confirm_first_marker(self):
        """第一桩现场确认：生成回条并签发下一桩凭据"""
        receipt, message, dedup = self.rounds.confirm_marker(
            self.round_id, 1, self.credential, 32.636667, 117.263333, 8.0
        )
        self.assertIsNotNone(receipt, message)
        self.assertFalse(dedup)
        self.assertEqual(receipt["采用版本"], "v1")
        self.assertEqual(receipt["班次名称"], "2026-12-01 早班")
        state = self.rounds.get_round_state(self.round_id)
        self.assertTrue(state["待归线"])
        self.assertNotEqual(state["接续凭据"], self.credential)
        self.__class__.credential = state["接续凭据"]

    def test_08_next_marker_blocked_before_return_to_route(self):
        """未回到巡护路线前不能办理后续段落"""
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 2, self.credential, *OLD_SITE, 10.0
        )
        self.assertIsNone(receipt)
        self.assertIn("归线", message)

    def test_09_return_to_route_checks_corridor(self):
        """归线确认：远离路线拒绝，回到走廊内放行"""
        ok, message = self.rounds.return_to_route(self.round_id, 32.60, 117.25)
        self.assertFalse(ok)
        self.assertIn("尚未回到巡护路线", message)
        # 两桩之间的路线走廊中点
        ok, message = self.rounds.return_to_route(self.round_id, 32.6308, 117.2671)
        self.assertTrue(ok, message)

    def test_10_correction_arrives_then_old_site_needs_approval(self):
        """坐标更正到达后，无批准在旧址确认被拒绝（偏差约90米）"""
        marker, message = self.markers.correct_coordinate(2, *NEW_SITE, "测绘更正（下游90米）", "测绘员")
        self.assertIsNotNone(marker, message)
        self.assertEqual(marker["现行版本"], "v2")
        distance = haversine_m(*OLD_SITE, *NEW_SITE)
        self.assertGreater(distance, CONFIRM_TOLERANCE_M)
        self.assertLess(distance, 100.0)
        receipt, message, _ = self.rounds.confirm_marker(
            self.round_id, 2, self.credential, *OLD_SITE, 10.0
        )
        self.assertIsNone(receipt)
        self.assertIn("偏差", message)

    def test_11_unverified_waypoint_shows_position_changed(self):
        """未核对的界桩能看出位置有变化；已核对的回条保持原坐标"""
        state = self.rounds.get_round_state(self.round_id)
        first, second = state["途经点"]
        self.assertFalse(first["位置已更正"])
        self.assertEqual(first["回条"]["采用版本"], "v1")
        self.assertTrue(second["位置已更正"])
        self.assertEqual(second["导航版本"], "v1")
        self.assertEqual(second["现行版本"], "v2")

    def test_12_signoff_approval_binds_old_site(self):
        """到场签收申请幂等；领班批准绑定申请时的版本与坐标"""
        signoff, message = self.rounds.request_signoff(self.round_id, 2, *OLD_SITE, 12.0)
        self.assertIsNotNone(signoff, message)
        self.assertEqual(signoff["status"], "待批准")
        self.assertEqual(signoff["申请版本"], "v1")
        again, _ = self.rounds.request_signoff(self.round_id, 2, *OLD_SITE, 12.0)
        self.assertEqual(again["id"], signoff["id"])
        decided, message = self.rounds.decide_signoff(signoff["id"], True, "王领班", "同意本班在旧址继续")
        self.assertEqual(decided["status"], "已批准")
        self.assertEqual(decided["批准人"], "王领班")
        self.__class__.signoff_id = signoff["id"]

    def test_13_late_checkin_interleaved_with_correction_yields_one_receipt(self):
        """迟到签到与坐标更正交错：只产生一份有效回条，坐标是实际走到的地方"""
        receipt, message, dedup = self.rounds.confirm_marker(
            self.round_id, 2, self.credential, 32.62505, 117.27088, 15.0
        )
        self.assertIsNotNone(receipt, message)
        self.assertFalse(dedup)
        self.assertEqual(receipt["采用版本"], "v1")
        self.assertEqual(receipt["关联签收单"], self.signoff_id)
        self.assertEqual((receipt["签到纬度"], receipt["签到经度"]), (32.62505, 117.27088))
        # 迟到重试（凭据已推进、更正已到达）不重复生成
        again, message, dedup = self.rounds.confirm_marker(
            self.round_id, 2, self.credential, 32.62505, 117.27088, 15.0
        )
        self.assertTrue(dedup)
        self.assertEqual(again["id"], receipt["id"])
        valid = [
            r for r in store.rows("patrol_receipt")
            if r["班次ID"] == self.round_id and r["界桩ID"] == 2 and r["status"] == "有效"
        ]
        self.assertEqual(len(valid), 1)
        self.__class__.old_receipt_id = receipt["id"]

    def test_14_receipt_keeps_coordinates_and_shift(self):
        """已核对的界桩能查到当时的坐标和班次，新版不替换原回条"""
        receipt = store.find("patrol_receipt", self.old_receipt_id)
        self.assertEqual(receipt["班次名称"], "2026-12-01 早班")
        self.assertAlmostEqual(receipt["签到纬度"], 32.62505, places=5)
        self.assertEqual(receipt["采用版本"], "v1")
        marker2 = store.find("marker", 2)
        self.assertEqual(marker2["现行版本"], "v2")

    def test_15_continuation_must_be_at_new_site(self):
        """接续必须在新址办理"""
        receipt, message = self.rounds.file_continuation(
            self.round_id, 2, *OLD_SITE, 10.0, "测试"
        )
        self.assertIsNone(receipt)
        self.assertIn("新址", message)

    def test_16_continuation_at_new_site_supersedes_but_keeps_history(self):
        """新址接续：原回条保留为历史，任意时刻只有一份有效回条"""
        receipt, message = self.rounds.file_continuation(
            self.round_id, 2, *NEW_SITE, 9.0, "测绘更正后到下游新址核对"
        )
        self.assertIsNotNone(receipt, message)
        self.assertEqual(receipt["回条类型"], "接续确认")
        self.assertEqual(receipt["采用版本"], "v2")
        old = store.find("patrol_receipt", self.old_receipt_id)
        self.assertEqual(old["status"], "已被接续")
        self.assertAlmostEqual(old["签到纬度"], 32.62505, places=5)
        valid = [
            r for r in store.rows("patrol_receipt")
            if r["班次ID"] == self.round_id and r["界桩ID"] == 2 and r["status"] == "有效"
        ]
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["id"], receipt["id"])

    def test_17_finish_round_summarizes_used_locations(self):
        """结束本轮：汇总每桩实际采用的地点"""
        state, message = self.rounds.finish_round(self.round_id)
        self.assertIsNotNone(state, message)
        self.assertEqual(state["班次"]["status"], "已结束")
        summary = {s["界桩编号"]: s for s in state["班次"]["采用地点汇总"]}
        self.assertEqual(summary["MARK-SHH-001"]["采用版本"], "v1")
        self.assertEqual(summary["MARK-SHH-002"]["采用版本"], "v2")
        self.assertEqual(summary["MARK-SHH-002"]["回条类型"], "接续确认")

    def test_18_next_shift_can_lookup_versions_and_used_site(self):
        """下一班次能查回两个版本和本轮确实采用的地点"""
        history = self.markers.patrol_history(2)
        self.assertEqual([v["版本"] for v in history["坐标版本"]], ["v1", "v2"])
        receipts = {(r["班次ID"], r["采用版本"], r["status"]) for r in history["回条"]}
        # 上一轮（班次1）v1 回条仍在；本轮 v1 回条被接续、v2 接续回条有效
        self.assertIn((1, "v1", "有效"), receipts)
        self.assertIn((self.round_id, "v1", "已被接续"), receipts)
        self.assertIn((self.round_id, "v2", "有效"), receipts)
        signoff = history["签收"][0]
        self.assertEqual(signoff["status"], "已批准")
        self.assertEqual(signoff["申请版本"], "v1")


class TestApprovalCorrectionInterleaving(unittest.TestCase):
    """交错时序：签收申请→更正到达→领班批准→迟到签到，批准对旧址仍有效。"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = fresh_db("_patrol_race.sqlite3")
        cls.rounds = PatrolRoundService()
        cls.markers = MarkerService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_correction_between_request_and_approval(self):
        # 路线4只有界桩3一个途经点；v1 在 (32.668056, 117.341667)
        state, message = self.rounds.start_round(4, "2026-12-01 午班", "赵巡护")
        self.assertIsNotNone(state, message)
        round_id = state["班次"]["id"]
        credential = state["接续凭据"]

        # 重新进入前台（重开手机）：进行中班次可恢复，凭据一致
        active = self.rounds.find_active_round(route_id=4, officer="赵巡护")
        self.assertEqual(active["班次"]["id"], round_id)
        self.assertEqual(active["接续凭据"], credential)

        # 巡护员在旧址请求签收
        signoff, _ = self.rounds.request_signoff(round_id, 3, 32.668056, 117.341667, 11.0)
        self.assertEqual(signoff["申请版本"], "v1")

        # 更正与批准几乎同时到达：先更正，后批准
        self.markers.correct_coordinate(3, 32.667246, 117.341667, "测绘更正（下游90米）", "测绘员")
        decided, _ = self.rounds.decide_signoff(signoff["id"], True, "王领班", "同意旧址继续本轮")
        self.assertEqual(decided["status"], "已批准")

        # 更正到达后重开手机：未核对的桩能看出位置变化
        state = self.rounds.get_round_state(round_id)
        self.assertTrue(state["途经点"][0]["位置已更正"])

        # 迟到签到落在旧址：凭批准生成唯一回条，坐标是实际走到的旧址
        receipt, message, dedup = self.rounds.confirm_marker(
            round_id, 3, credential, 32.668056, 117.341667, 11.0
        )
        self.assertIsNotNone(receipt, message)
        self.assertEqual(receipt["采用版本"], "v1")
        valid = [
            r for r in store.rows("patrol_receipt")
            if r["班次ID"] == round_id and r["界桩ID"] == 3 and r["status"] == "有效"
        ]
        self.assertEqual(len(valid), 1)

        # 单桩路线无需归线，直接用原批准结束本轮
        state, message = self.rounds.finish_round(round_id)
        self.assertIsNotNone(state, message)
        self.assertIn("按领班原批准在旧址完成", message)
        summary = state["班次"]["采用地点汇总"]
        self.assertEqual(summary[0]["采用版本"], "v1")

    def test_02_approval_then_later_correction_same_shift(self):
        """先批准沿用，再到达新更正：仍可按原批准结束本轮"""
        state, _ = self.rounds.start_round(4, "2026-12-01 晚班", "赵巡护")
        round_id = state["班次"]["id"]
        credential = state["接续凭据"]
        # 现行已是 v2（上一用例更正过），在 v2 处请求签收并批准
        signoff, _ = self.rounds.request_signoff(round_id, 3, 32.667246, 117.341667, 9.0)
        self.assertEqual(signoff["申请版本"], "v2")
        self.rounds.decide_signoff(signoff["id"], True, "王领班", "同意本班沿用现址")
        # 批准后又到达 v3 更正（再向下游90米）
        self.markers.correct_coordinate(3, 32.6664376, 117.341667, "测绘复核", "测绘员")
        receipt, message, _ = self.rounds.confirm_marker(
            round_id, 3, credential, 32.667246, 117.341667, 9.0
        )
        self.assertIsNotNone(receipt, message)
        self.assertEqual(receipt["采用版本"], "v2")
        state, message = self.rounds.finish_round(round_id)
        self.assertIsNotNone(state, message)
        self.assertIn("按领班原批准在旧址完成", message)
        # 三个版本都可查
        history = self.markers.patrol_history(3)
        self.assertEqual([v["版本"] for v in history["坐标版本"]], ["v1", "v2", "v3"])


class TestNavigationRefresh(unittest.TestCase):
    """刷新路线：未核对途经点可采纳新坐标，已核对回条不受影响。"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = fresh_db("_patrol_refresh.sqlite3")
        cls.rounds = PatrolRoundService()
        cls.markers = MarkerService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_refresh_navigation_adopts_correction(self):
        self.markers.add_to_route(4, 2)  # 界桩4 挂到已发布的路线2
        state, message = self.rounds.start_round(2, "2026-12-01 早班", "李监测")
        self.assertIsNotNone(state, message)
        round_id = state["班次"]["id"]
        self.assertEqual(state["途经点"][0]["导航版本"], "v1")

        self.markers.correct_coordinate(4, 32.596414, 117.3, "测绘更正（下游90米）", "测绘员")
        state = self.rounds.get_round_state(round_id)
        self.assertTrue(state["途经点"][0]["位置已更正"])

        state, message = self.rounds.refresh_navigation(round_id)
        self.assertIn("已更新 1 个", message)
        self.assertEqual(state["途经点"][0]["导航版本"], "v2")
        self.assertFalse(state["途经点"][0]["位置已更正"])

        # 采纳新坐标后可在新址确认
        receipt, message, _ = self.rounds.confirm_marker(
            round_id, 4, state["接续凭据"], 32.596414, 117.3, 10.0
        )
        self.assertIsNotNone(receipt, message)
        self.assertEqual(receipt["采用版本"], "v2")


if __name__ == "__main__":
    unittest.main()
