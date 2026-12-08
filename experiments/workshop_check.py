"""Exercise the two local screens; browser acceptance check, not a human trial."""

import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DESK, OBSERVER = "http://127.0.0.1:8502", "http://127.0.0.1:8501"
READ_JOURNAL = """
import json, sqlite3
from lab.store import db_path
c = sqlite3.connect(db_path().resolve().as_uri()+'?mode=ro', uri=True)
r = c.execute("SELECT id,ended FROM runs WHERE mode='interactive' ORDER BY started DESC LIMIT 1").fetchone()
rows = c.execute("SELECT session,action,route,switched,topic,effect FROM events WHERE run_id=? ORDER BY id",(r[0],))
states = c.execute("SELECT zone,status FROM samples WHERE run_id=? GROUP BY zone,status",(r[0],))
print(json.dumps(dict(run=r[0],ended=r[1],events=rows.fetchall(),states=states.fetchall())))
"""


def journal():
    return json.loads(subprocess.check_output(
        ["docker", "compose", "exec", "-T", "gateway", "python", "-c", READ_JOURNAL], cwd=ROOT))


def main():
    out = ROOT / "data" / "captures"
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        desk = browser.new_page(viewport={"width": 1360, "height": 920})
        errors = []
        desk.on("pageerror", lambda err: errors.append(str(err)))
        desk.goto(DESK)
        click = lambda name: desk.get_by_role("button", name=name, exact=True).click()

        def take_post():
            click("Prendre le poste")
            expect(desk.locator("#link")).to_have_text("En ligne", timeout=10000)
            expect(desk.locator("#flow")).not_to_have_text("—")

        def leave():
            click("Quitter le poste")
            expect(desk.locator("#link")).to_have_text("Poste fermé")

        take_post()
        desk.locator('[data-view="inventory"]').click()
        click("P-01 · Pompe de circulation")
        expect(desk.locator("#body")).to_contain_text("La pompe tourne")
        desk.screenshot(path=out / "pupitre-bureau.png")
        desk.set_viewport_size({"width": 390, "height": 844})
        assert not desk.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
        desk.screenshot(path=out / "pupitre-mobile.png", full_page=True)
        leave()
        first = journal()
        assert first["ended"] and not any(e[3] for e in first["events"])
        assert first["events"][-1][1] == "disconnect"

        desk.set_viewport_size({"width": 1360, "height": 920})
        take_post()
        other = browser.new_page()
        other.goto(DESK)
        other.get_by_role("button", name="Prendre le poste").click()
        expect(other.locator("#notice")).to_contain_text("occupé", timeout=10000)
        other.close()
        desk.locator('[data-view="archives"]').click()
        click("OT-214 · Contrôle de circulation")
        click("Pointer le bon OT-214")
        desk.locator('[data-view="console"]').click()
        click("Fermer V-01")
        expect(desk.locator("#flow")).to_have_text("0,0", timeout=8000)
        click("Ouvrir V-01")
        expect(desk.locator("#flow")).not_to_have_text("0,0", timeout=8000)
        desk.once("dialog", lambda d: d.accept())
        click("Mise en veille de B-01")
        expect(desk.locator("#pump")).to_have_text("arrêtée", timeout=8000)
        assert "clone" not in desk.locator("body").inner_text().lower()
        before = journal()
        obs = browser.new_page(viewport={"width": 1440, "height": 920})
        obs.goto(OBSERVER)
        expect(obs.locator(".run-band")).to_contain_text(before["run"], timeout=20000)
        expect(obs.locator(".visit-story")).to_contain_text("Le clone")
        obs.locator(".visit-story").scroll_into_view_if_needed()
        obs.screenshot(path=out / "parcours-defenseur.png")
        leave()
        second = journal()
        rows = second["events"]
        assert second["ended"] and second["run"] != first["run"]
        assert len({e[0] for e in rows}) == 1 and sum(e[1] == "connect" for e in rows) == 1
        assert sum(e[3] for e in rows) == 1 and rows[-1][1] == "disconnect"
        assert ["clone", "SHUTDOWN"] in second["states"] and ["real", "SHUTDOWN"] not in second["states"]
        assert ["real", "RUNNING"] in second["states"] and any(e[5] == "marker_matched" for e in rows)
        later = rows[next(i for i, e in enumerate(rows) if e[3]) + 1:]
        count = sum(e[1] in ("subscribe", "publish") for e in later)
        expect(obs.locator(".visit-story")).to_contain_text(f"{count} actions après la bascule", timeout=10000)
        assert not errors, errors
        print(f"Lecture ordinaire : {first['run']}, aucune bascule.")
        print(f"Parcours avec commande : {second['run']}, une connexion, une bascule, {count} actions suivantes.")
        print("Référence en marche, clone arrêté ; onglet concurrent refusé ; deux vues vérifiées.")
        browser.close()


if __name__ == "__main__":
    main()
