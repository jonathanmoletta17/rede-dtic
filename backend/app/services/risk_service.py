from sqlalchemy.ext.asyncio import AsyncSession
from app.models.asset import Asset
from typing import Dict, Any

class RiskService:
    @staticmethod
    def calculate_asset_risk(asset: Asset) -> int:
        """
        Calculates a dynamic risk score based on deep metadata and device type.
        Base score: 0-100
        """
        score = 0
        meta = asset.full_metadata or {}
        
        # 1. Device Type Base Risk
        type_risk = {
            "server": 20,
            "switch": 25,
            "workstation": 10,
            "notebook": 15,
            "camera": 30, # IoT often more vulnerable
            "printer": 20,
            "tv": 10
        }
        score += type_risk.get(asset.device_type, 5)

        # 2. Security Posture Checks (Deep Metadata)
        if asset.device_type == "notebook":
            if not meta.get("bitlocker_enabled"):
                score += 35 # High risk for lost notebooks
            if meta.get("battery_health") and int(str(meta.get("battery_health")).replace("%", "")) < 20:
                score += 5 # Operational risk

        if asset.device_type == "server":
            if meta.get("raid_status") != "optimal":
                score += 40 # Critical operational risk
            if "WinServer" in (asset.os_name or "") and not asset.has_antivirus:
                score += 30

        if asset.device_type in ["switch", "access_point"]:
            if not meta.get("firmware"):
                score += 15 # Visibility gap

        # 3. Connectivity Risk
        if asset.is_online:
            score += 5
            
        # Cap at 100
        return min(score, 100)

    @staticmethod
    def get_criticality_multiplier(device_type: str) -> float:
        multipliers = {
            "server": 1.5,
            "switch": 2.0,
            "workstation": 1.0,
            "notebook": 1.0,
            "tv": 0.5,
            "camera": 0.8
        }
        return multipliers.get(device_type, 1.0)
