import os
from pathlib import Path
import sys

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from local import api, fresh_api_endpoint


def test_local_demo_allocates_distinct_vaults(tmp_path):
    env = fresh_api_endpoint(os.environ)
    with api(env, tmp_path), httpx.Client(base_url=env["AGN_API_URL"], timeout=15) as client:
        response = client.post("/v1/organizations/demo", json={})
        response.raise_for_status()
        demo = response.json()
        assert len(set(demo["deployment"].values())) == 4
        response = client.get(f"/v1/organizations/{demo['id']}/network",
                              headers={"Authorization": f"Bearer {demo['demoToken']}"})
        response.raise_for_status()
        data = response.json()
        assert len(data["agents"]) >= 6
        assert data["lenderCashBaseUnits"] == "650000000"
