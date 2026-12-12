

def test_pairings_survive_a_server_restart_and_only_fingerprints_are_stored(tmp_path):
    from app.link.manager import MissionLink
    store = tmp_path / "paired_devices.json"
    a = MissionLink("op-token", True, store=store)
    gs = a.claim_ground_station("op-token")
    sim = a.redeem(a.new_code(gs.token)["code"])
    assert gs.token not in store.read_text() and sim.token not in store.read_text()  # tokens never on disk
    b = MissionLink("op-token", True, store=store)  # the server restarts
    assert b.device(gs.token).role == "ground_station" and b.device(sim.token).role == "simulator"
    assert b.admit("c1", "simulator", sim.token) is None and b.device("not-a-token") is None
    b.unpair("simulator")
    assert MissionLink("op-token", True, store=store).device(sim.token) is None
