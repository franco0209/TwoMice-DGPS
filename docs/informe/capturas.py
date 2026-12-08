"""Capturas de la aplicación en marcha para el informe.

Requiere backend (:8000) y frontend (:5173) activos y Playwright:  pip install playwright && playwright install chromium
Uso: python docs/informe/capturas.py
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
URL = "http://localhost:5173"
SESSION = "offline-20261207-133418"

with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 900}, color_scheme="light", device_scale_factor=1.6)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)

    def settle(ms=3500):
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(ms)

    def shot(locator, name):
        locator.scroll_into_view_if_needed()
        settle()
        locator.screenshot(path=str(OUT / name))
        print(name)

    nav = page.locator("nav, aside").first

    # módulo Antena con la medición real del VNA
    page.locator("input[type=file]").first.set_input_files(str(OUT.parents[1] / "data" / "medicionMM.s1p"))
    settle()
    box = page.locator("main").bounding_box()
    page.screenshot(path=str(OUT / "app_antena.png"), full_page=True,
                    clip={"x": box["x"], "y": 0, "width": box["width"], "height": 805})
    print("app_antena.png")
    nav.get_by_text("Adquisición").click()
    shot(page.locator("section.card", has_text="Grabar y procesar (dos RTL-SDR"), "app_captura.png")

    nav.get_by_text("Comparación").click()
    page.locator("select").first.select_option(SESSION)
    settle()

    # panel de fusión: mapa en sus tres pasos
    card = page.locator("section.card", has=page.locator(".map-badge"))
    card.wait_for()
    for label, name in (("1 · Un receptor", "app_mapa1.png"), ("2 · Fusión de dos", "app_mapa2.png"),
                        ("3 · Con portadora", "app_mapa3.png")):
        card.get_by_role("button", name=label).click()
        shot(card, name)
    shot(page.locator("section.card", has_text="CEP95 por método"), "app_barras.png")
    shot(page.locator("section.card", has_text="Nube de lecturas"), "app_nube.png")

    cloud = page.locator("section.card", has_text="Nube de lecturas")
    cloud.locator("select").select_option("diff_pos")
    shot(cloud, "app_nube_diferencial.png")

    # mapa del diferencial en posición
    top = page.locator(".seg").first
    top.get_by_role("button", name="3 · Comparar").click()
    shot(page.locator("section.card", has_text="Sobre el mapa"), "app_diferencial.png")
    print("errores de la página:", errors or "ninguno")
