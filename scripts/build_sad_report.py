from __future__ import annotations

import math
import re
import textwrap
import uuid
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".docx-work" / "sad-report"
FIGURES = WORK / "figures"
SOURCES = WORK / "drawio"
DELIVERABLES = ROOT / "deliverables" / "sad-design"
DOCX_OUT = DELIVERABLES / "VEXTRO_SAD_Design_Abdul_Munim.docx"
PDF_OUT = DELIVERABLES / "VEXTRO_SAD_Design_Abdul_Munim.pdf"
SOURCE_ZIP = DELIVERABLES / "VEXTRO_SAD_Editable_Diagram_Sources.zip"

W, H = 2200, 1350
NAVY = "#17365D"
BLUE = "#2F5597"
PURPLE = "#6E4BD9"
TEAL = "#157A7A"
GREEN = "#2E7D32"
ORANGE = "#C56A00"
RED = "#B42318"
INK = "#152033"
GRAY = "#667085"
LINE = "#B8C2D1"
PALE_BLUE = "#EAF2F8"
PALE_PURPLE = "#F0ECFF"
PALE_GREEN = "#EAF6ED"
PALE_ORANGE = "#FFF3E4"
PALE_RED = "#FDECEC"
SURFACE = "#F7F9FC"
WHITE = "#FFFFFF"

FONT_REG = Path(r"C:\Windows\Fonts\arial.ttf")
FONT_BOLD = Path(r"C:\Windows\Fonts\arialbd.ttf")
if not FONT_REG.exists():
    FONT_REG = Path(r"C:\Windows\Fonts\calibri.ttf")
if not FONT_BOLD.exists():
    FONT_BOLD = Path(r"C:\Windows\Fonts\calibrib.ttf")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), size)


def ensure_dirs() -> None:
    for path in (WORK, FIGURES, SOURCES, DELIVERABLES):
        path.mkdir(parents=True, exist_ok=True)


class Canvas:
    def __init__(self, title: str, subtitle: str = "") -> None:
        self.image = Image.new("RGB", (W, H), WHITE)
        self.draw = ImageDraw.Draw(self.image)
        self.draw.rectangle((0, 0, W, 105), fill=NAVY)
        self.draw.text((55, 22), title, font=font(40, True), fill=WHITE)
        if subtitle:
            self.draw.text((58, 72), subtitle, font=font(21), fill="#DCE7F5")
        self.draw.text((W - 235, 40), "VEXTRO", font=font(25, True), fill="#C9D8EC")

    def save(self, name: str) -> Path:
        path = FIGURES / f"{name}.png"
        self.image.save(path, dpi=(220, 220), optimize=True)
        return path

    def text(self, xy, text: str, size=27, bold=False, fill=INK, anchor=None, align="left") -> None:
        self.draw.multiline_text(xy, text, font=font(size, bold), fill=fill, anchor=anchor, align=align, spacing=6)

    def wrapped(self, box, text: str, size=25, bold=False, fill=INK, align="center", padding=18) -> None:
        x, y, w, h = box
        f = font(size, bold)
        avg = max(8, int((w - 2 * padding) / (size * 0.56)))
        lines = []
        for paragraph in text.split("\n"):
            lines.extend(textwrap.wrap(paragraph, width=avg) or [""])
        content = "\n".join(lines)
        bb = self.draw.multiline_textbbox((0, 0), content, font=f, spacing=5, align=align)
        th = bb[3] - bb[1]
        tx = x + w / 2 if align == "center" else x + padding
        anchor = "mm" if align == "center" else "lm"
        self.draw.multiline_text((tx, y + h / 2), content, font=f, fill=fill, anchor=anchor, align=align, spacing=5)

    def box(self, x, y, w, h, title: str, body: str = "", fill=PALE_BLUE, outline=BLUE,
            radius=18, title_size=27, body_size=22) -> None:
        self.draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=fill, outline=outline, width=3)
        if body:
            title_h = min(58, h * 0.30)
            self.draw.rounded_rectangle((x, y, x + w, y + title_h), radius=radius, fill=outline, outline=outline, width=2)
            self.draw.rectangle((x, y + title_h - radius, x + w, y + title_h), fill=outline)
            self.wrapped((x + 5, y + 3, w - 10, title_h - 6), title, title_size, True, WHITE)
            self.wrapped((x + 8, y + title_h + 3, w - 16, h - title_h - 6), body, body_size, False, INK, "left", 14)
        else:
            self.wrapped((x, y, w, h), title, title_size, True, INK)

    def ellipse(self, x, y, w, h, text: str, fill=WHITE, outline=BLUE, size=22) -> None:
        self.draw.ellipse((x, y, x + w, y + h), fill=fill, outline=outline, width=3)
        self.wrapped((x + 8, y + 5, w - 16, h - 10), text, size, False, INK)

    def actor(self, x, y, label: str, side="left") -> None:
        cx = x + 55
        self.draw.ellipse((cx - 18, y, cx + 18, y + 36), outline=INK, width=4)
        self.draw.line((cx, y + 36, cx, y + 103), fill=INK, width=4)
        self.draw.line((cx - 40, y + 62, cx + 40, y + 62), fill=INK, width=4)
        self.draw.line((cx, y + 103, cx - 32, y + 145), fill=INK, width=4)
        self.draw.line((cx, y + 103, cx + 32, y + 145), fill=INK, width=4)
        self.wrapped((x - 40, y + 150, 190, 64), label, 21, True, INK)

    def line(self, x1, y1, x2, y2, fill=GRAY, width=4, dashed=False) -> None:
        if not dashed:
            self.draw.line((x1, y1, x2, y2), fill=fill, width=width)
            return
        length = math.dist((x1, y1), (x2, y2))
        if length == 0:
            return
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        pos = 0
        while pos < length:
            end = min(pos + 16, length)
            self.draw.line((x1 + ux * pos, y1 + uy * pos, x1 + ux * end, y1 + uy * end), fill=fill, width=width)
            pos += 28

    def arrow(self, x1, y1, x2, y2, label="", fill=GRAY, width=4, dashed=False,
              label_offset=(0, -25)) -> None:
        self.line(x1, y1, x2, y2, fill, width, dashed)
        angle = math.atan2(y2 - y1, x2 - x1)
        size = 16
        p1 = (x2 - size * math.cos(angle - 0.55), y2 - size * math.sin(angle - 0.55))
        p2 = (x2 - size * math.cos(angle + 0.55), y2 - size * math.sin(angle + 0.55))
        self.draw.polygon([(x2, y2), p1, p2], fill=fill)
        if label:
            mx, my = (x1 + x2) / 2 + label_offset[0], (y1 + y2) / 2 + label_offset[1]
            bb = self.draw.textbbox((0, 0), label, font=font(20, True))
            bw, bh = bb[2] - bb[0] + 18, bb[3] - bb[1] + 12
            self.draw.rounded_rectangle((mx - bw / 2, my - bh / 2, mx + bw / 2, my + bh / 2), radius=8, fill=WHITE, outline=LINE, width=1)
            self.draw.text((mx, my), label, font=font(20, True), fill=INK, anchor="mm")

    def diamond(self, cx, cy, w, h, text: str, fill=PALE_ORANGE, outline=ORANGE) -> None:
        pts = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
        self.draw.polygon(pts, fill=fill, outline=outline)
        self.draw.line(pts + [pts[0]], fill=outline, width=3)
        self.wrapped((cx - w / 2 + 15, cy - h / 2 + 10, w - 30, h - 20), text, 20, True)

    def database(self, x, y, w, h, title: str, body="") -> None:
        self.draw.rectangle((x, y + 28, x + w, y + h - 28), fill=PALE_PURPLE, outline=PURPLE, width=3)
        self.draw.ellipse((x, y, x + w, y + 56), fill="#E4DCFF", outline=PURPLE, width=3)
        self.draw.ellipse((x, y + h - 56, x + w, y + h), fill=PALE_PURPLE, outline=PURPLE, width=3)
        self.wrapped((x + 10, y + 25, w - 20, 72), title, 27, True)
        if body:
            self.wrapped((x + 18, y + 90, w - 36, h - 120), body, 20, False, INK, "left")


def title_note(c: Canvas, text: str) -> None:
    c.draw.rounded_rectangle((55, H - 66, W - 55, H - 25), radius=10, fill=SURFACE, outline=LINE, width=2)
    c.draw.text((W / 2, H - 45), text, font=font(19), fill=GRAY, anchor="mm")


def architecture_diagram() -> Path:
    c = Canvas("System Architecture Diagram", "Layered client-server architecture with asynchronous acquisition and intelligence workers")
    layers = [
        (140, 150, 1920, 150, "UI\nLayer", ["Public Web", "Consumer Workspace", "SME Workspace", "Admin Workspace"], PALE_BLUE, BLUE),
        (140, 345, 1920, 185, "API\nLayer", ["Auth API", "Catalog and Search", "Price Intelligence", "Review and Trust", "SME and Reports", "Admin API"], PALE_PURPLE, PURPLE),
        (140, 575, 1920, 195, "Domain\nServices", ["Identity", "Catalog and Matching", "Comparison", "Forecasting", "Notifications", "Assistant", "SME Analytics"], PALE_GREEN, GREEN),
        (140, 815, 1920, 165, "Background Processing", ["Scrapy Collectors", "Normalization", "Alert Jobs", "ML Inference", "Digest and Reports"], PALE_ORANGE, ORANGE),
        (140, 1025, 1920, 180, "Data and\nExternal Systems", ["PostgreSQL", "Model Artifacts", "Report Files", "Marketplaces", "SMTP and Web Push"], PALE_RED, RED),
    ]
    centers = []
    for x, y, w, h, label, items, fill, outline in layers:
        c.draw.rounded_rectangle((x, y, x + w, y + h), radius=20, fill="#FBFCFE", outline=outline, width=3)
        c.draw.rounded_rectangle((x, y, x + 185, y + h), radius=20, fill=outline, outline=outline, width=2)
        c.draw.rectangle((x + 165, y, x + 185, y + h), fill=outline)
        c.wrapped((x + 8, y + 12, 168, h - 24), label, 23, True, WHITE)
        gap = 20
        iw = (w - 225 - gap * (len(items) - 1)) / len(items)
        row_centers = []
        for i, item in enumerate(items):
            ix = x + 205 + i * (iw + gap)
            c.box(ix, y + 28, iw, h - 56, item, fill=fill, outline=outline, title_size=22)
            row_centers.append((ix + iw / 2, y + h / 2))
        centers.append(row_centers)
    for idx in range(len(layers) - 1):
        c.arrow(W / 2, layers[idx][1] + layers[idx][3], W / 2, layers[idx + 1][1], "HTTPS / internal calls" if idx == 0 else "")
    title_note(c, "Architecture style: layered client-server with service and repository separation; background workloads run outside the request path.")
    return c.save("03_01_system_architecture")


def use_case_diagram() -> Path:
    c = Canvas("Use Case Diagram", "All user roles and external systems within the VEXTRO system boundary")
    boundary = (330, 145, 1540, 1090)
    c.draw.rounded_rectangle((boundary[0], boundary[1], boundary[0] + boundary[2], boundary[1] + boundary[3]), radius=24, fill="#FCFDFF", outline=NAVY, width=4)
    c.draw.text((boundary[0] + 25, boundary[1] + 18), "VEXTRO System", font=font(28, True), fill=NAVY)
    actors = [
        (65, 210, "Visitor"), (65, 500, "Consumer"), (65, 820, "SME User"),
        (1970, 190, "Administrator"), (1970, 480, "Scheduler"),
        (1970, 745, "Marketplace"), (1970, 1005, "Delivery Provider"),
    ]
    for x, y, label in actors:
        c.actor(x, y, label)
    cases = [
        (390, 210, "Register / Login"), (730, 210, "Search Products"), (1070, 210, "Compare Listings"), (1410, 210, "View Product Details"),
        (390, 370, "View Price History"), (730, 370, "Create Price Alert"), (1070, 370, "Use Shopping Assistant"), (1410, 370, "View Review and Trust"),
        (390, 565, "Manage Business Profile"), (730, 565, "Import Sales Data"), (1070, 565, "Monitor Competitors"), (1410, 565, "Run Pricing Scenario"),
        (390, 755, "Manage Users and Roles"), (730, 755, "Manage Catalog"), (1070, 755, "Resolve Product Matches"), (1410, 755, "Monitor Scrapers and Models"),
        (390, 945, "Collect Marketplace Data"), (730, 945, "Normalize and Match"), (1070, 945, "Generate AI Results"), (1410, 945, "Dispatch Alerts and Reports"),
    ]
    for x, y, label in cases:
        c.ellipse(x, y, 300, 105, label, fill=PALE_BLUE if y < 500 else PALE_PURPLE if y < 700 else PALE_GREEN if y < 900 else PALE_ORANGE)
    connections = [
        ((175, 275), (390, 260)), ((175, 565), (730, 260)), ((175, 565), (1070, 260)), ((175, 565), (730, 420)), ((175, 565), (1070, 420)),
        ((175, 885), (390, 615)), ((175, 885), (730, 615)), ((175, 885), (1070, 615)), ((175, 885), (1410, 615)),
        ((1970, 255), (1710, 805)), ((1970, 255), (1370, 805)), ((1970, 255), (1030, 805)), ((1970, 255), (690, 805)),
        ((1970, 545), (1710, 995)), ((1970, 810), (690, 995)), ((1970, 810), (350, 995)), ((1970, 1070), (1710, 995)),
    ]
    for a, b in connections:
        c.line(*a, *b, fill="#98A2B3", width=3)
    c.arrow(880, 1010, 1070, 1010, "valid records")
    c.arrow(1220, 1010, 1410, 1010, "events")
    title_note(c, "The boundary separates VEXTRO responsibilities from marketplaces, scheduling and delivery services.")
    return c.save("04_01_use_case")


def class_diagram() -> Path:
    c = Canvas("Class Diagram", "Main domain classes with important attributes, operations and multiplicity")
    classes = [
        (70, 155, "User", ["id: bigint", "email: string", "roles: Role[*]"], ["register()", "createAlert()"]),
        (750, 155, "CanonicalProduct", ["id: bigint", "name: string", "categoryId: bigint"], ["search()", "compareOffers()"]),
        (1430, 155, "ProductVariant", ["id: bigint", "sku: string", "attributes: json"], ["getListings()", "getForecast()"]),
        (70, 525, "PriceAlert", ["targetPrice: decimal", "isActive: bool", "isTriggered: bool"], ["evaluate(price)", "deactivate()"]),
        (750, 525, "ProductListing", ["platformId: bigint", "sellerId: bigint", "currentPrice: decimal"], ["recordPrice()", "updateAvailability()"]),
        (1430, 525, "PriceHistory", ["price: decimal", "observedAt: datetime", "source: string"], ["validate()", "summarize()"]),
        (70, 895, "Organization", ["id: bigint", "name: string", "industry: string"], ["addMember()", "createProduct()"]),
        (750, 895, "BusinessProduct", ["internalSku: string", "sellingPrice: decimal", "stock: int"], ["calculateGap()", "simulatePrice()"]),
        (1430, 895, "PendingProductMatch", ["status: string", "confidence: int", "payload: json"], ["resolve(variant)", "dismiss()", "replay()"]),
    ]
    for x, y, name, attrs, methods in classes:
        c.draw.rounded_rectangle((x, y, x + 600, y + 290), radius=16, fill=WHITE, outline=BLUE, width=3)
        c.draw.rounded_rectangle((x, y, x + 600, y + 55), radius=16, fill=NAVY, outline=NAVY, width=2)
        c.draw.rectangle((x, y + 39, x + 600, y + 55), fill=NAVY)
        c.draw.text((x + 300, y + 28), name, font=font(28, True), fill=WHITE, anchor="mm")
        c.draw.line((x, y + 170, x + 600, y + 170), fill=LINE, width=2)
        c.text((x + 20, y + 72), "\n".join(f"- {item}" for item in attrs), 21, False)
        c.text((x + 20, y + 184), "\n".join(f"+ {item}" for item in methods), 21, False, BLUE)
    # Connect box boundaries rather than centres so association lines remain readable.
    relations = [
        (1350, 300, 1430, 300, "1 contains 1..*", (0, -28)),
        (370, 445, 370, 525, "1 owns 0..*", (90, 0)),
        (670, 590, 750, 420, "0..* targets 0..1", (0, -32)),
        (1430, 445, 1350, 590, "1 listed as 0..*", (0, -30)),
        (1350, 670, 1430, 670, "1 records 0..*", (0, -28)),
        (670, 1040, 750, 1040, "1 owns 0..*", (0, -28)),
    ]
    for x1, y1, x2, y2, label, offset in relations:
        c.arrow(x1, y1, x2, y2, label, fill="#8091A7", width=3, label_offset=offset)
    title_note(c, "The class view uses the same names as the database entities, use cases and service interfaces.")
    return c.save("04_02_class")


def sequence_diagram(name: str, title: str, participants: list[str], messages: list[tuple[int, int, str, bool]], note: str) -> Path:
    c = Canvas(title, "Ordered interactions for a main VEXTRO use case")
    left, right = 120, W - 120
    step = (right - left) / (len(participants) - 1)
    xs = [left + i * step for i in range(len(participants))]
    for x, p in zip(xs, participants):
        c.box(x - 120, 145, 240, 85, p, fill=PALE_BLUE, outline=BLUE, title_size=21)
        c.line(x, 230, x, 1215, fill="#A9B4C3", width=2, dashed=True)
    y = 290
    for idx, (src, dst, label, dashed) in enumerate(messages, start=1):
        x1, x2 = xs[src], xs[dst]
        color = BLUE if not dashed else GRAY
        c.arrow(x1, y, x2, y, f"{idx}. {label}", fill=color, width=3, dashed=dashed, label_offset=(0, -24))
        y += 95
    title_note(c, note)
    return c.save(name)


def activity_alert_diagram() -> Path:
    c = Canvas("Activity Diagram for Price Alert", "Swimlanes show responsibility from user configuration to multi-channel delivery")
    lanes = ["Consumer", "React UI", "FastAPI", "Alert Worker", "Delivery Channels"]
    lx, top, lane_w, bottom = 60, 150, 416, 1220
    for i, lane in enumerate(lanes):
        x = lx + i * lane_w
        c.draw.rectangle((x, top, x + lane_w, bottom), fill=WHITE if i % 2 == 0 else "#FAFBFD", outline=LINE, width=2)
        c.draw.rectangle((x, top, x + lane_w, top + 62), fill=NAVY, outline=NAVY)
        c.draw.text((x + lane_w / 2, top + 31), lane, font=font(23, True), fill=WHITE, anchor="mm")
    nodes = [
        (0, 260, "Open product and set target"), (1, 400, "Validate form and submit"), (2, 540, "Authorize user and save alert"),
        (3, 680, "Receive new price observation"), (3, 825, "Evaluate active targets"), (3, 980, "Target reached?"),
        (4, 1110, "Create in-app event and queue email / push"),
    ]
    centers = []
    for lane, y, label in nodes:
        x = lx + lane * lane_w + 58
        if "?" in label:
            c.diamond(x + 150, y + 45, 260, 90, label)
            centers.append((x + 150, y + 45))
        else:
            c.box(x, y, 300, 90, label, fill=PALE_BLUE if lane < 3 else PALE_ORANGE if lane == 3 else PALE_GREEN, outline=BLUE if lane < 3 else ORANGE if lane == 3 else GREEN, title_size=21)
            centers.append((x + 150, y + 45))
    c.draw.ellipse((120, 185, 160, 225), fill=INK)
    c.arrow(140, 225, centers[0][0], centers[0][1] - 45)
    for a, b in zip(centers, centers[1:]):
        c.arrow(a[0], a[1] + 45, b[0], b[1] - 45)
    c.arrow(centers[5][0] + 130, centers[5][1], centers[6][0] - 150, centers[6][1], "yes", label_offset=(0, -28))
    c.arrow(centers[5][0] - 130, centers[5][1], centers[4][0] - 150, centers[4][1], "no; keep active", label_offset=(0, -28))
    title_note(c, "The worker never rolls back a stored price because email or push delivery fails.")
    return c.save("04_06_activity_price_alert")


def activity_ingestion_diagram() -> Path:
    c = Canvas("Activity Diagram for Marketplace Ingestion", "Swimlanes cover collection, validation, automated matching and administrator review")
    lanes = ["Scheduler", "Scraper", "Ingestion API", "Matching Service", "Administrator"]
    lx, top, lane_w, bottom = 60, 150, 416, 1220
    for i, lane in enumerate(lanes):
        x = lx + i * lane_w
        c.draw.rectangle((x, top, x + lane_w, bottom), fill=WHITE if i % 2 == 0 else "#FAFBFD", outline=LINE, width=2)
        c.draw.rectangle((x, top, x + lane_w, top + 62), fill=NAVY, outline=NAVY)
        c.draw.text((x + lane_w / 2, top + 31), lane, font=font(23, True), fill=WHITE, anchor="mm")
    steps = [
        (0, 245, "Start scheduled run"), (1, 370, "Fetch permitted listings and reviews"), (1, 500, "Clean title, price and attributes"),
        (2, 630, "Validate ingestion key and payload"), (3, 760, "Resolve exact variant"), (3, 900, "Confidence acceptable?"),
        (2, 1040, "Upsert listing and price history"), (4, 1040, "Review pending match"), (3, 1160, "Replay approved payload"),
    ]
    centers = []
    for lane, y, label in steps:
        x = lx + lane * lane_w + 48
        if "?" in label:
            c.diamond(x + 160, y + 43, 300, 86, label)
            centers.append((x + 160, y + 43))
        else:
            c.box(x, y, 320, 84, label, fill=PALE_BLUE if lane < 3 else PALE_PURPLE if lane == 3 else PALE_GREEN, outline=BLUE if lane < 3 else PURPLE if lane == 3 else GREEN, title_size=20)
            centers.append((x + 160, y + 42))
    c.draw.ellipse((120, 185, 160, 225), fill=INK)
    c.arrow(140, 225, centers[0][0], centers[0][1] - 42)
    for i in range(5):
        c.arrow(centers[i][0], centers[i][1] + 42, centers[i + 1][0], centers[i + 1][1] - 42)
    c.arrow(centers[5][0] - 150, centers[5][1], centers[6][0] + 160, centers[6][1], "yes", label_offset=(0, -28))
    c.arrow(centers[5][0] + 150, centers[5][1], centers[7][0] - 160, centers[7][1], "no", label_offset=(0, -28))
    c.arrow(centers[7][0], centers[7][1] + 42, centers[8][0], centers[8][1] - 42, "approve")
    c.arrow(centers[8][0] - 160, centers[8][1], centers[6][0] + 160, centers[6][1], "upsert")
    title_note(c, "Ambiguous records enter a durable review queue; only approved mappings become reusable external identities.")
    return c.save("04_07_activity_ingestion")


def state_diagram() -> Path:
    c = Canvas("State Machine Diagram for Pending Product Match", "The lifecycle of an ambiguous marketplace listing")
    c.draw.ellipse((120, 610, 172, 662), fill=INK)
    states = {
        "Pending": (320, 510, 340, 160, PALE_ORANGE, ORANGE),
        "Resolved": (850, 280, 340, 160, PALE_BLUE, BLUE),
        "Replayed": (1470, 280, 340, 160, PALE_GREEN, GREEN),
        "Dismissed": (850, 820, 340, 160, PALE_RED, RED),
    }
    for name, (x, y, w, h, fill, outline) in states.items():
        c.box(x, y, w, h, name, fill=fill, outline=outline, title_size=29)
    c.arrow(172, 636, 320, 590, "low confidence record")
    c.arrow(660, 560, 850, 390, "administrator assigns variant")
    c.arrow(1190, 360, 1470, 360, "replay succeeds")
    c.arrow(1470, 420, 1190, 455, "replay fails; preserve assignment", dashed=True)
    c.arrow(660, 640, 850, 880, "administrator dismisses")
    c.draw.ellipse((1925, 320, 2005, 400), outline=INK, width=4)
    c.draw.ellipse((1942, 337, 1988, 383), fill=INK)
    c.arrow(1810, 360, 1925, 360)
    c.draw.ellipse((1360, 860, 1440, 940), outline=INK, width=4)
    c.draw.ellipse((1377, 877, 1423, 923), fill=INK)
    c.arrow(1190, 900, 1360, 900)
    c.box(510, 1020, 1190, 120, "State data: status, suggested variant, assigned variant, resolver, timestamps and replay result", fill=SURFACE, outline=LINE, title_size=23)
    title_note(c, "The transitions use the same pending, resolved, replayed and dismissed values enforced by the database constraint.")
    return c.save("04_08_state_pending_match")


def component_diagram() -> Path:
    c = Canvas("Component Diagram", "Provided and required interfaces between VEXTRO software components")
    groups = [
        (55, 145, 610, 1040, "Web Client", PALE_BLUE, BLUE),
        (715, 145, 810, 1040, "Application Platform", PALE_PURPLE, PURPLE),
        (1575, 145, 570, 1040, "Data and External Services", PALE_GREEN, GREEN),
    ]
    for x, y, w, h, label, fill, outline in groups:
        c.draw.rounded_rectangle((x, y, x + w, y + h), radius=20, fill="#FCFDFF", outline=outline, width=3)
        c.draw.text((x + 25, y + 22), label, font=font(27, True), fill=outline)
    client = [(110, 240, "React UI"), (110, 450, "Role Routing"), (110, 660, "API Client"), (110, 870, "Charts and Reports")]
    app = [(770, 230, "FastAPI Routers"), (1120, 230, "Auth and RBAC"), (770, 470, "Domain Services"), (1120, 470, "Repositories"), (770, 710, "Scraper Scheduler"), (1120, 710, "ML Adapters"), (945, 940, "Notification Dispatcher")]
    ext = [(1630, 240, "PostgreSQL"), (1900, 240, "File Store"), (1630, 500, "Marketplaces"), (1900, 500, "Gemini / ML Models"), (1630, 760, "SMTP"), (1900, 760, "Web Push")]
    for x, y, label in client:
        c.box(x, y, 500, 130, label, fill=PALE_BLUE, outline=BLUE, title_size=24)
    for x, y, label in app:
        c.box(x, y, 340 if x != 945 else 430, 145, label, fill=PALE_PURPLE, outline=PURPLE, title_size=23)
    for x, y, label in ext:
        c.box(x, y, 230, 145, label, fill=PALE_GREEN, outline=GREEN, title_size=20)
    c.arrow(610, 725, 770, 300, "requires REST/JSON")
    c.arrow(1120, 300, 1110, 300, "provides JWT", label_offset=(0, -30))
    c.arrow(940, 375, 940, 470, "calls")
    c.arrow(1290, 615, 1630, 310, "SQLAlchemy / TCP")
    c.arrow(940, 855, 1630, 570, "HTTP collection")
    c.arrow(1290, 855, 1900, 570, "model inference")
    c.arrow(1160, 1010, 1630, 830, "SMTP/TLS")
    c.arrow(1160, 1050, 1900, 830, "VAPID Web Push")
    c.arrow(610, 935, 1900, 310, "downloads PDF/XLSX", label_offset=(0, -20))
    title_note(c, "Interfaces remain explicit: browser APIs use HTTPS, ingestion uses a service key and database access stays behind repositories.")
    return c.save("03_02_component")


def deployment_diagram() -> Path:
    c = Canvas("Deployment Diagram", "Target production topology and deployed artifacts")
    nodes = [
        (60, 210, 360, 320, "Client Device", "Browser\nReact application\nHTTPS client", PALE_BLUE, BLUE),
        (520, 170, 430, 390, "Frontend Node", "Nginx\nStatic Vite bundle\nTLS termination / proxy", PALE_GREEN, GREEN),
        (1050, 140, 500, 450, "Application Node", "FastAPI API\nUvicorn workers\nAlembic migration runner\nBackground scheduler", PALE_PURPLE, PURPLE),
        (1650, 190, 430, 360, "Database Node", "PostgreSQL 17\nPersistent volume\nScheduled pg_dump", PALE_ORANGE, ORANGE),
        (500, 760, 430, 330, "Worker Node", "Scrapy spiders\nNormalization\nML inference\nDigest and outbox jobs", PALE_RED, RED),
        (1120, 760, 430, 330, "Artifact Storage", "Model artifacts\nReports\nBackup archives", SURFACE, GRAY),
        (1710, 760, 360, 330, "External Services", "Marketplaces\nOAuth providers\nSMTP\nWeb Push", PALE_BLUE, BLUE),
    ]
    for x, y, w, h, title, body, fill, outline in nodes:
        c.draw.polygon([(x, y + 28), (x + 24, y), (x + w + 24, y), (x + w, y + 28)], fill="#E9EEF5", outline=outline)
        c.draw.polygon([(x + w, y + 28), (x + w + 24, y), (x + w + 24, y + h - 28), (x + w, y + h)], fill="#DDE5F0", outline=outline)
        c.box(x, y + 28, w, h - 28, title, body, fill=fill, outline=outline, title_size=25, body_size=21)
    c.arrow(420, 370, 520, 365, "HTTPS 443")
    c.arrow(950, 365, 1050, 365, "reverse proxy /api")
    c.arrow(1550, 365, 1650, 365, "TCP 5432")
    c.arrow(730, 760, 1180, 590, "service key + REST")
    c.arrow(930, 925, 1120, 925, "read/write artifacts")
    c.arrow(1550, 500, 1710, 800, "provider APIs", label_offset=(10, -28))
    c.arrow(1550, 925, 1710, 925, "email / push")
    title_note(c, "Docker Compose can host these nodes on one machine for demonstration; the interfaces allow independent production scaling.")
    return c.save("03_03_deployment")


def erd_diagram(name: str, title: str, entities: list[tuple[str, list[str]]], relations: list[tuple[str, str, str]]) -> Path:
    c = Canvas(title, "Primary keys, foreign keys and cardinality for one coherent database domain")
    cols = 4
    rows = math.ceil(len(entities) / cols)
    box_w = 490
    box_h = min(300, int(1000 / rows))
    x0, y0, gx, gy = 75, 165, 35, 35
    positions = {}
    for i, (name_e, fields) in enumerate(entities):
        col, row = i % cols, i // cols
        x, y = x0 + col * (box_w + gx), y0 + row * (box_h + gy)
        positions[name_e] = (x, y, box_w, box_h)
    for name_e, fields in entities:
        x, y, bw, bh = positions[name_e]
        c.box(x, y, bw, bh, name_e, "\n".join(fields), fill=WHITE, outline=NAVY, title_size=22, body_size=18)
    grid = {entity_name: (i % cols, i // cols) for i, (entity_name, _) in enumerate(entities)}

    def relation_label(cx, cy, label):
        bb = c.draw.textbbox((0, 0), label, font=font(18, True))
        lw, lh = bb[2] - bb[0] + 16, bb[3] - bb[1] + 10
        c.draw.rounded_rectangle((cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2), radius=7, fill=WHITE, outline=LINE, width=1)
        c.draw.text((cx, cy), label, font=font(18, True), fill=INK, anchor="mm")

    # Route associations through row/column gutters so connectors do not obscure fields.
    for a, b, label in relations:
        if a not in positions or b not in positions:
            continue
        ax, ay, aw, ah = positions[a]
        bx, by, bw, bh = positions[b]
        acx, acy = ax + aw / 2, ay + ah / 2
        bcx, bcy = bx + bw / 2, by + bh / 2
        acol, arow = grid[a]
        bcol, brow = grid[b]
        if arow == brow and abs(acol - bcol) == 1:
            if bcol > acol:
                c.arrow(ax + aw, acy, bx, bcy, label, fill="#8091A7", width=3, label_offset=(0, -18))
            else:
                c.arrow(ax, acy, bx + bw, bcy, label, fill="#8091A7", width=3, label_offset=(0, -18))
        elif acol == bcol and abs(arow - brow) == 1:
            if brow > arow:
                c.arrow(acx, ay + ah, bcx, by, label, fill="#8091A7", width=3, label_offset=(45, 0))
            else:
                c.arrow(acx, ay, bcx, by + bh, label, fill="#8091A7", width=3, label_offset=(45, 0))
        elif abs(arow - brow) == 1:
            if brow > arow:
                corridor_y = (ay + ah + by) / 2
                c.line(acx, ay + ah, acx, corridor_y, fill="#8091A7", width=3)
                c.line(acx, corridor_y, bcx, corridor_y, fill="#8091A7", width=3)
                c.arrow(bcx, corridor_y, bcx, by, fill="#8091A7", width=3)
            else:
                corridor_y = (ay + by + bh) / 2
                c.line(acx, ay, acx, corridor_y, fill="#8091A7", width=3)
                c.line(acx, corridor_y, bcx, corridor_y, fill="#8091A7", width=3)
                c.arrow(bcx, corridor_y, bcx, by + bh, fill="#8091A7", width=3)
            relation_label((acx + bcx) / 2, corridor_y - 18, label)
        else:
            # Longer relationships travel above the grid and down the right outer gutter.
            corridor_x = W - 42
            corridor_y = y0 - 25
            c.line(acx, ay, acx, corridor_y, fill="#8091A7", width=3)
            c.line(acx, corridor_y, corridor_x, corridor_y, fill="#8091A7", width=3)
            c.line(corridor_x, corridor_y, corridor_x, bcy, fill="#8091A7", width=3)
            c.arrow(corridor_x, bcy, bx + bw, bcy, fill="#8091A7", width=3)
            relation_label((acx + corridor_x) / 2, corridor_y - 16, label)
    title_note(c, "PK and FK markers match the target database design; cardinalities remain consistent with class and use-case models.")
    return c.save(name)


def dfd_context_diagram() -> Path:
    c = Canvas("Data Flow Diagram Context View", "External entities exchange data with VEXTRO as one logical process")
    c.ellipse(760, 410, 680, 380, "0\nVEXTRO Market Intelligence\nand Decision Support System", fill=PALE_PURPLE, outline=PURPLE, size=28)
    externals = [
        (90, 180, "Consumer", PALE_BLUE, BLUE), (90, 880, "SME User", PALE_GREEN, GREEN),
        (1780, 180, "Administrator", PALE_ORANGE, ORANGE), (1780, 880, "Marketplaces", PALE_RED, RED),
        (760, 1030, "OAuth, SMTP and Push Providers", SURFACE, GRAY),
    ]
    for x, y, label, fill, outline in externals:
        c.box(x, y, 330 if x != 760 else 680, 150, label, fill=fill, outline=outline, title_size=23)
    flows = [
        (420, 255, 760, 500, "queries, alerts, preferences"), (760, 600, 420, 315, "comparisons and guidance"),
        (420, 955, 760, 690, "sales, products, scenarios"), (760, 720, 420, 1015, "analytics and reports"),
        (1780, 255, 1440, 500, "catalog and monitoring actions"), (1440, 590, 1780, 330, "metrics and review queue"),
        (1780, 955, 1440, 690, "listings, prices, reviews"), (1440, 740, 1780, 1020, "permitted requests"),
        (1100, 1030, 1100, 790, "identity and delivery events"),
    ]
    for x1, y1, x2, y2, label in flows:
        c.arrow(x1, y1, x2, y2, label, label_offset=(0, -20))
    title_note(c, "No external actor reads the database directly; every flow crosses a defined application interface.")
    return c.save("06_01_dfd_context")


def dfd_level1_diagram() -> Path:
    c = Canvas("Data Flow Diagram Level 1", "Major processes, data stores and external flows")
    processes = [
        (180, 230, "1.0 Identity and Access"), (180, 540, "2.0 Catalog and Comparison"), (180, 850, "3.0 Acquisition and Matching"),
        (900, 230, "4.0 Price, Review and AI Intelligence"), (900, 540, "5.0 SME Analytics and Pricing"), (900, 850, "6.0 Notifications and Reports"),
    ]
    for x, y, label in processes:
        c.ellipse(x, y, 520, 170, label, fill=PALE_BLUE if x < 500 else PALE_PURPLE, outline=BLUE if x < 500 else PURPLE, size=23)
    stores = [
        (1600, 170, "D1 Identity Store"), (1600, 380, "D2 Catalog and Prices"), (1600, 590, "D3 Reviews and Models"), (1600, 800, "D4 SME and Sales"), (1600, 1010, "D5 Events and Reports"),
    ]
    for x, y, label in stores:
        c.database(x, y, 430, 150, label)
    c.box(60, 1110, 520, 120, "Users and Administrators", fill=SURFACE, outline=GRAY, title_size=23)
    c.box(780, 1110, 520, 120, "Marketplaces and Providers", fill=SURFACE, outline=GRAY, title_size=23)
    for px, py, label in processes:
        target = 0 if "Identity" in label else 1 if "Catalog" in label or "Acquisition" in label else 2 if "Price" in label else 3 if "SME" in label else 4
        sx, sy, slabel = stores[target]
        c.arrow(px + 520, py + 85, sx, sy + 75, "read/write")
    c.arrow(320, 1110, 320, 400, "requests and responses")
    c.arrow(1040, 1110, 440, 1020, "product data")
    c.arrow(1040, 1110, 1160, 1020, "delivery and provider calls")
    c.arrow(700, 625, 900, 625, "catalog facts")
    c.arrow(1160, 400, 1160, 540, "intelligence")
    c.arrow(1160, 710, 1160, 850, "events")
    title_note(c, "Level 1 decomposes the context process while preserving the same stores and interfaces shown in the architecture.")
    return c.save("06_02_dfd_level1")


def ui_wireframes() -> Path:
    c = Canvas("Human Interface Wireframes", "Role-specific desktop layouts for Consumer, SME and Administrator users")
    screens = [
        (70, 180, "Consumer Product Intelligence", ["Search and filters", "Best offer", "Price history chart", "Buy or wait guidance", "Create alert"]),
        (770, 180, "SME Intelligence Workspace", ["Business products", "Competitor gaps", "Sales trend", "Pricing simulator", "Export report"]),
        (1470, 180, "Administrator Console", ["System metrics", "User management", "Catalog and listings", "Pending matches", "Scrape health"]),
    ]
    for x, y, title, items in screens:
        sw, sh = 640, 930
        c.draw.rounded_rectangle((x, y, x + sw, y + sh), radius=24, fill=WHITE, outline=NAVY, width=4)
        c.draw.rectangle((x, y, x + sw, y + 70), fill=NAVY)
        c.draw.text((x + 25, y + 35), "VEXTRO", font=font(24, True), fill=WHITE, anchor="lm")
        c.draw.text((x + sw - 25, y + 35), title, font=font(17, True), fill="#DCE7F5", anchor="rm")
        c.draw.rectangle((x, y + 70, x + 145, y + sh), fill="#F2F5F9", outline=LINE)
        for i, item in enumerate(items):
            yy = y + 120 + i * 88
            c.draw.rounded_rectangle((x + 18, yy, x + 128, yy + 58), radius=10, fill=PALE_BLUE if i == 0 else WHITE, outline=LINE)
            c.wrapped((x + 24, yy + 5, 98, 48), item, 14, i == 0, INK)
        c.draw.rounded_rectangle((x + 175, y + 105, x + sw - 25, y + 185), radius=16, fill=SURFACE, outline=LINE)
        c.text((x + 200, y + 130), "Page title and role-relevant actions", 22, True)
        c.draw.rounded_rectangle((x + 175, y + 220, x + 380, y + 380), radius=14, fill=PALE_PURPLE, outline=PURPLE)
        c.draw.rounded_rectangle((x + 405, y + 220, x + sw - 25, y + 380), radius=14, fill=PALE_GREEN, outline=GREEN)
        c.draw.rounded_rectangle((x + 175, y + 415, x + sw - 25, y + 700), radius=14, fill=WHITE, outline=LINE)
        for k in range(4):
            yy = y + 465 + k * 48
            c.draw.line((x + 210, yy, x + sw - 70, yy), fill="#D8DFEA", width=3)
        c.draw.rounded_rectangle((x + 175, y + 735, x + sw - 25, y + 870), radius=14, fill=PALE_ORANGE, outline=ORANGE)
        c.text((x + 195, y + 760), "Alerts, explanations and next actions", 19, True)
    title_note(c, "The same navigation shell adapts by role; primary tasks remain visible without exposing unauthorized modules.")
    return c.save("07_01_ui_wireframes")


def create_figures() -> dict[str, Path]:
    figures = {
        "architecture": architecture_diagram(),
        "component": component_diagram(),
        "deployment": deployment_diagram(),
        "use_case": use_case_diagram(),
        "class": class_diagram(),
        "seq_compare": sequence_diagram(
            "04_03_sequence_compare",
            "Sequence Diagram for Search and Comparison",
            ["Consumer", "React UI", "Catalog API", "Comparison Service", "PostgreSQL"],
            [
                (0, 1, "enter filters and search", False), (1, 2, "GET /products with filters", False),
                (2, 3, "search catalog", False), (3, 4, "query products, variants and listings", False),
                (4, 3, "matching offers", True), (3, 2, "normalized comparison DTO", True),
                (2, 1, "JSON results", True), (0, 1, "select products to compare", False),
                (1, 2, "GET /products/compare", False), (2, 3, "build side-by-side result", False),
            ],
            "Variant identity prevents storage, model or category mismatches from entering the comparison.",
        ),
        "seq_alert": sequence_diagram(
            "04_04_sequence_alert",
            "Sequence Diagram for Price Alert Notification",
            ["Consumer", "React UI", "Alert API", "Price Alert Service", "PostgreSQL", "Dispatcher"],
            [
                (0, 1, "submit target price", False), (1, 2, "POST /price-alerts", False),
                (2, 3, "create alert", False), (3, 4, "store active alert", False),
                (4, 3, "saved alert", True), (3, 2, "alert response", True),
                (5, 3, "evaluate after price observation", False), (3, 4, "mark triggered and create event", False),
                (4, 5, "committed event", True), (5, 0, "in-app, email or push notification", True),
            ],
            "The notification event is committed before secondary delivery channels run.",
        ),
        "seq_ingest": sequence_diagram(
            "04_05_sequence_ingestion",
            "Sequence Diagram for Listing Ingestion and Matching",
            ["Scheduler", "Scrapy Spider", "Ingestion API", "Matching Service", "PostgreSQL", "Administrator"],
            [
                (0, 1, "start marketplace crawl", False), (1, 2, "POST normalized item with service key", False),
                (2, 3, "resolve product variant", False), (3, 4, "load catalog and mappings", False),
                (4, 3, "candidate variants", True), (3, 4, "upsert listing or pending match", False),
                (4, 2, "ingestion outcome", True), (5, 2, "approve uncertain match", False),
                (2, 3, "assign variant and replay payload", False), (3, 4, "store reusable mapping and price", False),
            ],
            "Low-confidence data never contaminates the canonical catalog; it waits for administrator review.",
        ),
        "activity_alert": activity_alert_diagram(),
        "activity_ingest": activity_ingestion_diagram(),
        "state": state_diagram(),
        "erd_core": erd_diagram(
            "05_01_erd_core",
            "ER Diagram for Identity and Catalog",
            [
                ("USERS", ["PK id", "UK email", "full_name", "password_hash"]), ("ROLES", ["PK id", "UK name"]),
                ("USER_ROLES", ["PK/FK user_id", "PK/FK role_id"]), ("REFRESH_TOKENS", ["PK id", "FK user_id", "UK token_hash"]),
                ("CATEGORIES", ["PK id", "FK parent_id", "UK slug"]), ("BRANDS", ["PK id", "UK name", "UK slug"]),
                ("CANONICAL_PRODUCTS", ["PK id", "FK category_id", "FK brand_id", "name", "model"]),
                ("PRODUCT_VARIANTS", ["PK id", "FK canonical_product_id", "sku", "variant_attributes"]),
                ("PLATFORMS", ["PK id", "UK code", "name"]), ("SELLERS", ["PK id", "FK platform_id", "name"]),
                ("PRODUCT_LISTINGS", ["PK id", "FK platform_id", "FK product_variant_id", "FK seller_id", "current_price"]),
                ("PRODUCT_IMAGES", ["PK id", "FK canonical_product_id", "FK listing_id", "image_url"]),
            ],
            [("USERS", "USER_ROLES", "1:N"), ("ROLES", "USER_ROLES", "1:N"), ("USERS", "REFRESH_TOKENS", "1:N"),
             ("CATEGORIES", "CANONICAL_PRODUCTS", "1:N"), ("BRANDS", "CANONICAL_PRODUCTS", "1:N"),
             ("CANONICAL_PRODUCTS", "PRODUCT_VARIANTS", "1:N"), ("PRODUCT_VARIANTS", "PRODUCT_LISTINGS", "1:N"),
             ("PLATFORMS", "PRODUCT_LISTINGS", "1:N"), ("SELLERS", "PRODUCT_LISTINGS", "1:N")],
        ),
        "erd_intelligence": erd_diagram(
            "05_02_erd_intelligence",
            "ER Diagram for Price, Review and AI Intelligence",
            [
                ("PRICE_HISTORY", ["PK id", "FK listing_id", "price", "observed_at"]), ("PRICE_ALERTS", ["PK id", "FK user_id", "FK product/listing", "target_price"]),
                ("PRICE_FORECASTS", ["PK id", "FK product_variant_id", "model_version", "predicted_price"]), ("RAW_REVIEWS", ["PK id", "FK listing_id", "FK seller_id", "review_text"]),
                ("REVIEW_ANALYSES", ["PK id", "FK raw_review_id", "sentiment", "risk_score"]), ("SELLER_TRUST_ANALYSES", ["PK id", "FK seller_id", "trust_score", "model_version"]),
                ("ASSISTANT_CONVERSATIONS", ["PK id", "FK user_id", "title", "context"]), ("ASSISTANT_MESSAGES", ["PK id", "FK conversation_id", "role", "content"]),
                ("NOTIFICATIONS", ["PK id", "FK user_id", "type", "is_read"]), ("NOTIFICATION_EVENTS", ["PK id", "FK user_id", "UK event_key"]),
                ("NOTIFICATION_DELIVERIES", ["PK id", "FK event_id", "channel", "status"]), ("MODEL_VERSIONS", ["PK id", "name", "version", "is_active"]),
            ],
            [("PRICE_HISTORY", "PRICE_ALERTS", "observed vs target"), ("RAW_REVIEWS", "REVIEW_ANALYSES", "1:0..1"),
             ("SELLER_TRUST_ANALYSES", "MODEL_VERSIONS", "N:1"), ("ASSISTANT_CONVERSATIONS", "ASSISTANT_MESSAGES", "1:N"),
             ("NOTIFICATIONS", "NOTIFICATION_EVENTS", "0..1:1"), ("NOTIFICATION_EVENTS", "NOTIFICATION_DELIVERIES", "1:N"),
             ("PRICE_FORECASTS", "MODEL_VERSIONS", "N:1")],
        ),
        "erd_sme": erd_diagram(
            "05_03_erd_sme",
            "ER Diagram for SME, Acquisition and Operations",
            [
                ("ORGANIZATIONS", ["PK id", "name", "industry"]), ("ORGANIZATION_USERS", ["PK/FK organization_id", "PK/FK user_id", "role"]),
                ("BUSINESS_PRODUCTS", ["PK id", "FK organization_id", "FK product_variant_id", "internal_sku"]),
                ("COMPETITOR_WATCHLISTS", ["PK id", "FK business_product_id", "FK listing_id"]),
                ("SALES_IMPORTS", ["PK id", "FK organization_id", "FK uploaded_by", "status"]), ("SALES_RECORDS", ["PK id", "FK sales_import_id", "FK business_product_id", "sale_date"]),
                ("PRICING_SCENARIOS", ["PK id", "FK business_product_id", "proposed_price", "expected_margin"]),
                ("DEMAND_FORECASTS", ["PK id", "FK business_product_id", "model_version", "predicted_demand"]),
                ("SCRAPE_RUNS", ["PK id", "platform", "status", "started_at"]), ("SCRAPE_ERRORS", ["PK id", "FK scrape_run_id", "error_type"]),
                ("PENDING_PRODUCT_MATCHES", ["PK id", "platform_code", "status", "match_confidence"]), ("REPORTS", ["PK id", "FK requested_by", "FK organization_id", "report_type"]),
            ],
            [("ORGANIZATIONS", "ORGANIZATION_USERS", "1:N"), ("ORGANIZATIONS", "BUSINESS_PRODUCTS", "1:N"),
             ("BUSINESS_PRODUCTS", "COMPETITOR_WATCHLISTS", "1:N"), ("ORGANIZATIONS", "SALES_IMPORTS", "1:N"),
             ("SALES_IMPORTS", "SALES_RECORDS", "1:N"), ("BUSINESS_PRODUCTS", "SALES_RECORDS", "1:N"),
             ("BUSINESS_PRODUCTS", "PRICING_SCENARIOS", "1:N"), ("BUSINESS_PRODUCTS", "DEMAND_FORECASTS", "1:N"),
             ("SCRAPE_RUNS", "SCRAPE_ERRORS", "1:N"), ("ORGANIZATIONS", "REPORTS", "0..1:N")],
        ),
        "dfd_context": dfd_context_diagram(),
        "dfd_level1": dfd_level1_diagram(),
        "ui": ui_wireframes(),
    }
    return figures


# ---------------------------------------------------------------------------
# draw.io source generation
# ---------------------------------------------------------------------------

def mx_style(kind: str, fill: str = "#EAF2F8", stroke: str = "#2F5597") -> str:
    common = f"whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontColor=#152033;fontSize=14;"
    if kind == "ellipse":
        return "ellipse;" + common
    if kind == "actor":
        return "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;" + common
    if kind == "database":
        return "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=15;" + common
    if kind == "swimlane":
        return "swimlane;horizontal=0;startSize=28;" + common
    return "rounded=1;arcSize=10;" + common


def add_vertex(root, cell_id: str, label: str, x, y, w, h, kind="rect", fill="#EAF2F8", stroke="#2F5597", parent="1") -> None:
    cell = ET.SubElement(root, "mxCell", id=cell_id, value=label, style=mx_style(kind, fill, stroke), vertex="1", parent=parent)
    ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})


def add_edge(root, cell_id: str, source: str, target: str, label="") -> None:
    style = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;endArrow=block;endFill=1;fontSize=12;"
    cell = ET.SubElement(root, "mxCell", id=cell_id, value=label, style=style, edge="1", parent="1", source=source, target=target)
    ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})


def diagram_page(name: str, nodes: list[tuple], edges: list[tuple]) -> ET.Element:
    diagram = ET.Element("diagram", id=str(uuid.uuid4()), name=name)
    model = ET.SubElement(diagram, "mxGraphModel", dx="1400", dy="800", grid="1", gridSize="10", guides="1", tooltips="1", connect="1", arrows="1", fold="1", page="1", pageScale="1", pageWidth="1600", pageHeight="1000", math="0", shadow="0")
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    for node in nodes:
        add_vertex(root, *node)
    for edge in edges:
        add_edge(root, *edge)
    return diagram


def create_drawio_sources() -> None:
    pages: list[ET.Element] = []

    def network_page(name: str, labels: list[str], edge_pairs: list[tuple[int, int, str]], cols=4, kind="rect") -> None:
        nodes = []
        for i, label in enumerate(labels):
            x = 80 + (i % cols) * 360
            y = 80 + (i // cols) * 180
            nodes.append((f"n{i}", label, x, y, 280, 110, kind, "#EAF2F8", "#2F5597"))
        edges = [(f"e{i}", f"n{a}", f"n{b}", label) for i, (a, b, label) in enumerate(edge_pairs)]
        pages.append(diagram_page(name, nodes, edges))

    network_page("System Architecture", ["React Web Application", "FastAPI Routers", "Domain Services", "Repositories", "Background Jobs", "Scrapy Collectors", "ML Services", "PostgreSQL", "Model and Report Files", "Marketplaces", "SMTP and Web Push"],
                 [(0, 1, "HTTPS/JSON"), (1, 2, "calls"), (2, 3, "queries"), (3, 7, "SQLAlchemy"), (4, 5, "schedules"), (5, 2, "ingestion API"), (4, 6, "inference"), (6, 7, "results"), (2, 8, "reports"), (5, 9, "permitted HTTP"), (4, 10, "delivery")])
    actors = ["Visitor", "Consumer", "SME User", "Administrator", "Scheduler", "Marketplace", "Delivery Provider"]
    cases = ["Register and Login", "Search Products", "Compare Listings", "View Price History", "Create Price Alert", "Use Shopping Assistant", "Manage Business Products", "Import Sales Data", "Monitor Competitors", "Run Pricing Scenario", "Manage Users", "Resolve Product Matches", "Collect Marketplace Data", "Normalize and Match", "Dispatch Alerts and Reports"]
    nodes = []
    for i, a in enumerate(actors):
        nodes.append((f"a{i}", a, 30 if i < 3 else 1450, 80 + (i % 4) * 190, 100, 140, "actor", "#FFFFFF", "#152033"))
    for i, u in enumerate(cases):
        nodes.append((f"u{i}", u, 250 + (i % 3) * 380, 70 + (i // 3) * 150, 300, 90, "ellipse", "#F0ECFF", "#6E4BD9"))
    pairs = [("a0", "u0"), ("a1", "u1"), ("a1", "u2"), ("a1", "u4"), ("a1", "u5"), ("a2", "u6"), ("a2", "u7"), ("a2", "u8"), ("a2", "u9"), ("a3", "u10"), ("a3", "u11"), ("a4", "u12"), ("a5", "u12"), ("a4", "u14"), ("a6", "u14")]
    pages.append(diagram_page("Use Case Diagram", nodes, [(f"e{i}", a, b, "") for i, (a, b) in enumerate(pairs)]))
    class_labels = [
        "User\n- id\n- email\n- roles\n+ register()\n+ createAlert()", "CanonicalProduct\n- id\n- name\n- categoryId\n+ search()\n+ compareOffers()",
        "ProductVariant\n- id\n- sku\n- attributes\n+ getListings()", "ProductListing\n- platformId\n- sellerId\n- currentPrice\n+ recordPrice()",
        "PriceHistory\n- price\n- observedAt\n+ summarize()", "PriceAlert\n- targetPrice\n- isActive\n+ evaluate()\n+ deactivate()",
        "Organization\n- id\n- name\n+ addMember()", "BusinessProduct\n- internalSku\n- sellingPrice\n+ simulatePrice()", "PendingProductMatch\n- status\n- confidence\n+ resolve()\n+ replay()",
    ]
    network_page("Class Diagram", class_labels, [(1, 2, "1 contains 1..*"), (2, 3, "1 listed as 0..*"), (3, 4, "1 records 0..*"), (0, 5, "1 owns 0..*"), (6, 7, "1 owns 0..*"), (8, 2, "0..* proposes 0..1")], cols=3)
    sequence_sets = [
        ("Sequence Search and Comparison", ["Consumer", "React UI", "Catalog API", "Comparison Service", "PostgreSQL"], [(0, 1, "search filters"), (1, 2, "GET /products"), (2, 3, "search"), (3, 4, "query catalog"), (4, 3, "offers"), (3, 2, "comparison"), (2, 1, "JSON")]),
        ("Sequence Price Alert", ["Consumer", "React UI", "Alert API", "Alert Service", "PostgreSQL", "Dispatcher"], [(0, 1, "target price"), (1, 2, "POST alert"), (2, 3, "create"), (3, 4, "store"), (5, 3, "evaluate"), (3, 4, "trigger event"), (4, 5, "committed event"), (5, 0, "notify")]),
        ("Sequence Listing Ingestion", ["Scheduler", "Scrapy Spider", "Ingestion API", "Matching Service", "PostgreSQL", "Administrator"], [(0, 1, "start crawl"), (1, 2, "normalized item"), (2, 3, "resolve variant"), (3, 4, "catalog lookup"), (3, 4, "listing or pending match"), (5, 2, "approve match"), (2, 3, "replay")]),
    ]
    for page_name, labels, edges in sequence_sets:
        network_page(page_name, labels, edges, cols=len(labels))
    network_page("Activity Price Alert", ["Consumer sets target", "UI validates", "API saves alert", "Worker receives price", "Evaluate targets", "Target reached?", "Queue notification", "Deliver in-app/email/push"], [(i, i + 1, "") for i in range(7)], cols=4)
    network_page("Activity Marketplace Ingestion", ["Start scheduled run", "Collect listing", "Clean and validate", "Resolve variant", "Confidence acceptable?", "Upsert listing", "Pending review", "Approve and replay"], [(0, 1, ""), (1, 2, ""), (2, 3, ""), (3, 4, ""), (4, 5, "yes"), (4, 6, "no"), (6, 7, "approve"), (7, 5, "replay")], cols=4)
    network_page("State Pending Product Match", ["Initial", "Pending", "Resolved", "Replayed", "Dismissed", "Final"], [(0, 1, "low confidence"), (1, 2, "assign variant"), (2, 3, "replay succeeds"), (2, 2, "replay fails"), (1, 4, "dismiss"), (3, 5, ""), (4, 5, "")], cols=3)
    network_page("Component Diagram", ["React UI", "API Client", "FastAPI Routers", "Auth and RBAC", "Domain Services", "Repositories", "Scraper Scheduler", "ML Adapters", "Notification Dispatcher", "PostgreSQL", "File Store", "Marketplaces", "SMTP", "Web Push"], [(0, 1, "uses"), (1, 2, "REST/JSON"), (2, 3, "JWT"), (2, 4, "calls"), (4, 5, "queries"), (5, 9, "SQLAlchemy"), (6, 11, "HTTP"), (6, 2, "ingestion"), (7, 9, "results"), (8, 12, "SMTP/TLS"), (8, 13, "VAPID"), (4, 10, "reports")])
    network_page("Deployment Diagram", ["Client Device\nBrowser and React", "Frontend Node\nNginx and static bundle", "Application Node\nFastAPI and Uvicorn", "Worker Node\nScrapy and schedulers", "Database Node\nPostgreSQL", "Artifact Storage", "External Services"], [(0, 1, "HTTPS"), (1, 2, "/api proxy"), (2, 4, "TCP 5432"), (3, 2, "service API"), (3, 4, "SQL"), (2, 5, "reports/models"), (3, 6, "marketplace/provider APIs")])
    erd_pages = {
        "ERD Identity and Catalog": ["USERS", "ROLES", "USER_ROLES", "REFRESH_TOKENS", "CATEGORIES", "BRANDS", "CANONICAL_PRODUCTS", "PRODUCT_VARIANTS", "PLATFORMS", "SELLERS", "PRODUCT_LISTINGS", "PRODUCT_IMAGES"],
        "ERD Intelligence": ["PRICE_HISTORY", "PRICE_ALERTS", "PRICE_FORECASTS", "RAW_REVIEWS", "REVIEW_ANALYSES", "SELLER_TRUST_ANALYSES", "ASSISTANT_CONVERSATIONS", "ASSISTANT_MESSAGES", "NOTIFICATIONS", "NOTIFICATION_EVENTS", "NOTIFICATION_DELIVERIES", "MODEL_VERSIONS"],
        "ERD SME and Operations": ["ORGANIZATIONS", "ORGANIZATION_USERS", "BUSINESS_PRODUCTS", "COMPETITOR_WATCHLISTS", "SALES_IMPORTS", "SALES_RECORDS", "PRICING_SCENARIOS", "DEMAND_FORECASTS", "SCRAPE_RUNS", "SCRAPE_ERRORS", "PENDING_PRODUCT_MATCHES", "REPORTS"],
    }
    for page_name, labels in erd_pages.items():
        network_page(page_name, labels, [(i, i + 1, "1:N") for i in range(len(labels) - 1)], cols=4)
    network_page("DFD Context", ["Consumer", "SME User", "Administrator", "Marketplaces", "Providers", "VEXTRO System"], [(0, 5, "queries/alerts"), (1, 5, "sales/products"), (2, 5, "admin actions"), (3, 5, "listings/prices"), (4, 5, "identity/delivery")], cols=3)
    network_page("DFD Level 1", ["Identity and Access", "Catalog and Comparison", "Acquisition and Matching", "Price Review and AI", "SME Analytics", "Notifications and Reports", "Identity Store", "Catalog and Prices", "Reviews and Models", "SME and Sales", "Events and Reports"], [(0, 6, "R/W"), (1, 7, "R/W"), (2, 7, "R/W"), (3, 8, "R/W"), (4, 9, "R/W"), (5, 10, "R/W"), (1, 3, "facts"), (3, 5, "events")])
    network_page("UI Wireframes", ["Consumer\nSearch, compare, price history, alerts", "SME\nProducts, sales, competitor gaps, pricing", "Administrator\nUsers, catalog, matches, scraper health"], [], cols=3)

    mxfile = ET.Element("mxfile", host="app.diagrams.net", modified="2026-11-23T12:00:00.000Z", agent="OpenAI Codex", version="24.7.17", type="device", compressed="false")
    for page in pages:
        mxfile.append(page)
    combined_path = SOURCES / "VEXTRO_SAD_All_Diagrams.drawio"
    ET.ElementTree(mxfile).write(combined_path, encoding="utf-8", xml_declaration=True)
    for page in pages:
        single = ET.Element("mxfile", host="app.diagrams.net", modified="2026-11-23T12:00:00.000Z", agent="OpenAI Codex", version="24.7.17", type="device", compressed="false")
        single.append(page)
        safe = re.sub(r"[^A-Za-z0-9]+", "_", page.get("name", "diagram")).strip("_")
        ET.ElementTree(single).write(SOURCES / f"{safe}.drawio", encoding="utf-8", xml_declaration=True)


# ---------------------------------------------------------------------------
# DOCX authoring
# ---------------------------------------------------------------------------

def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=110, start=120, bottom=110, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color="D9D9D9", size="6") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = borders.find(qn(f"w:{edge}"))
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = tr_pr.find(qn("w:cantSplit"))
    if cant_split is None:
        cant_split = OxmlElement("w:cantSplit")
        tr_pr.append(cant_split)


def repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def set_run_font(run, size=11, bold=None, color="000000", name="Times New Roman") -> None:
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:ascii"), name)
    rpr.rFonts.set(qn("w:hAnsi"), name)
    rpr.rFonts.set(qn("w:cs"), name)
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def configure_doc(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Mm(20)
    section.bottom_margin = Mm(18)
    section.left_margin = Mm(23)
    section.right_margin = Mm(20)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_after = Pt(6)
    title = styles["Title"]
    title.font.name = "Times New Roman"
    title._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    title._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    title.font.size = Pt(24)
    title.font.bold = True
    title.font.color.rgb = RGBColor(0, 0, 0)
    ppr = title.element.get_or_add_pPr()
    border = ppr.find(qn("w:pBdr"))
    if border is not None:
        ppr.remove(border)
    for name, size, before, after in (("Heading 1", 16, 14, 8), ("Heading 2", 13, 11, 6), ("Heading 3", 11.5, 9, 4)):
        style = styles[name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    doc.settings.odd_and_even_pages_header_footer = False
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    doc.settings.element.append(update)
    doc.core_properties.title = "VEXTRO Software Design Specification"
    doc.core_properties.subject = "CS373L Semester Project Architecture and Design Diagrams"
    doc.core_properties.author = "Abdul Munim"
    doc.core_properties.keywords = "VEXTRO, SDS, UML, CS373L, Air University"


def add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def add_header_footer(section) -> None:
    section.header.is_linked_to_previous = False
    hp = section.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    hr = hp.add_run("VEXTRO Software Design Specification")
    set_run_font(hr, 8.5, False, "667085", "Arial")
    section.footer.is_linked_to_previous = False
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = fp.add_run("CS373L Semester Project    |    Page ")
    set_run_font(fr, 8.5, False, "667085", "Arial")
    add_page_field(fp)


def add_heading(doc: Document, text: str, level=1, page_break=False) -> None:
    p = doc.add_heading(text, level=level)
    if page_break:
        p.paragraph_format.page_break_before = True


def add_para(doc: Document, text: str, lead: str | None = None, align=WD_ALIGN_PARAGRAPH.JUSTIFY) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    if lead and text.startswith(lead):
        r1 = p.add_run(lead)
        set_run_font(r1, 11, True)
        r2 = p.add_run(text[len(lead):])
        set_run_font(r2, 11)
    else:
        r = p.add_run(text)
        set_run_font(r, 11)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(item)
        set_run_font(r, 11)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None, font_size=9.2) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    header = table.rows[0]
    repeat_header(header)
    for idx, label in enumerate(headers):
        cell = header.cells[idx]
        set_cell_shading(cell, "17365D")
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(label)
        set_run_font(r, font_size, True, "FFFFFF", "Arial")
        if widths:
            cell.width = Inches(widths[idx])
    for ridx, values in enumerate(rows):
        row = table.add_row()
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
        prevent_row_split(row)
        for cidx, value in enumerate(values):
            cell = row.cells[cidx]
            if ridx % 2:
                set_cell_shading(cell, "F4F7FB")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(value))
            set_run_font(r, font_size, False, "1F2937", "Arial")
            if widths:
                cell.width = Inches(widths[cidx])
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_toc(doc: Document) -> None:
    add_heading(doc, "Table of Contents", 1, page_break=True)
    p = doc.add_paragraph()
    run = p.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-3" \\h \\z \\u '
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:t")
    placeholder.text = "Right-click and update the table of contents if Word does not refresh it automatically."
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, placeholder, end])


def add_figure(doc: Document, image_path: Path, caption: str, width=6.55) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    inline = run.add_picture(str(image_path), width=Inches(width))
    doc_pr = inline._inline.docPr
    doc_pr.set("descr", caption)
    cp = doc.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.paragraph_format.space_before = Pt(4)
    cp.paragraph_format.space_after = Pt(8)
    cr = cp.add_run(caption)
    set_run_font(cr, 10, False, "000000", "Times New Roman")
    cr.italic = True


def add_landscape_figure(doc: Document, image_path: Path, caption: str) -> None:
    section = doc.add_section(WD_SECTION.NEW_PAGE)
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Mm(297)
    section.page_height = Mm(210)
    section.top_margin = Mm(14)
    section.bottom_margin = Mm(14)
    section.left_margin = Mm(16)
    section.right_margin = Mm(16)
    add_header_footer(section)
    add_figure(doc, image_path, caption, width=10.25)
    back = doc.add_section(WD_SECTION.NEW_PAGE)
    back.orientation = WD_ORIENT.PORTRAIT
    back.page_width = Mm(210)
    back.page_height = Mm(297)
    back.top_margin = Mm(20)
    back.bottom_margin = Mm(18)
    back.left_margin = Mm(23)
    back.right_margin = Mm(20)
    add_header_footer(back)


def add_explanation(doc: Document, represents: str, elements: str, decisions: str, consistency: str) -> None:
    add_para(doc, "What the diagram represents. " + represents, "What the diagram represents. ")
    add_para(doc, "Main elements. " + elements, "Main elements. ")
    add_para(doc, "Design decisions. " + decisions, "Design decisions. ")
    add_para(doc, "Consistency. " + consistency, "Consistency. ")


def parse_requirements(path: Path) -> list[tuple[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    result = []
    current = None
    buffer: list[str] = []
    for line in lines:
        m = re.match(r"^###\s+((?:FR|NFR)-[A-Z]+-\d+)", line)
        if m:
            if current:
                result.append((current, " ".join(buffer).strip()))
            current = m.group(1)
            buffer = []
        elif current and line.startswith("##"):
            result.append((current, " ".join(buffer).strip()))
            current = None
            buffer = []
        elif current and line.strip() and not line.startswith("---"):
            buffer.append(line.strip())
    if current:
        result.append((current, " ".join(buffer).strip()))
    return result


def requirement_mapping(req_id: str) -> tuple[str, str]:
    maps = {
        "FR-AUTH": ("Figure 4.1; User and Role classes; Auth API and RBAC component; USERS, ROLES and token tables", "backend/tests/test_auth.py; frontend protected routes"),
        "FR-DATA": ("Figures 4.5 and 4.7; Scraper Scheduler and Ingestion API; SCRAPE_RUNS and SCRAPE_ERRORS", "vextro_scraper tests; backend acquisition tests"),
        "FR-NORM": ("Figures 4.7 and 4.8; Matching Service; PendingProductMatch; catalog ERD", "matching, variant identity and pending match tests"),
        "FR-SEARCH": ("Figures 4.1 and 4.3; Catalog API and Catalog Service; product UI wireframe", "product catalog API and core tests"),
        "FR-COMP": ("Figures 4.1, 4.2 and 4.3; ProductVariant and ProductListing; comparison service", "product comparison and category scoping tests"),
        "FR-PRICE": ("Figures 4.4 and 4.6; PriceAlert, PriceHistory and Dispatcher; intelligence ERD", "price alert, price intelligence and notification tests"),
        "FR-REV": ("Review and Trust component; RAW_REVIEWS and REVIEW_ANALYSES; Figure 5.2", "review, community opinion and risk engine tests"),
        "FR-FORECAST": ("ML Adapters; PRICE_FORECASTS and MODEL_VERSIONS; ProductVariant class", "price forecast contract and price intelligence tests"),
        "FR-REC": ("Recommendation service within Domain Services; USER_EVENTS, USER_PREFERENCES and recommendation results in target data design", "assistant and catalog recommendation tests"),
        "FR-CONS": ("Consumer use cases and consumer wireframe; catalog, alert and assistant components", "frontend dashboard and consumer API contracts"),
        "FR-SME": ("SME use cases and wireframe; BusinessProduct and Organization classes; SME ERD", "backend SME, sales import and pricing advisor tests"),
        "FR-TRUST": ("Review and Trust component; RAW_REVIEWS and SELLER_TRUST_ANALYSES", "seller trust and review risk tests"),
        "FR-CHAT": ("Shopping Assistant use case; Assistant conversations/messages; ML adapter boundary", "assistant API and core tests"),
        "FR-NOTIF": ("Figures 4.4 and 4.6; Notification Dispatcher; NOTIFICATIONS, EVENTS and DELIVERIES", "notification delivery, preference and digest tests"),
        "FR-REPORT": ("Reports interface, Artifact Storage and SME wireframe; REPORTS target entity", "competitor report service and SME export tests"),
        "FR-ADMIN": ("Administrator use cases and wireframe; Admin API; pending match state machine", "admin users, dashboard and catalog tests"),
        "NFR-PERF": ("Layered architecture, repository queries, pagination and indexed data model", "API tests and production frontend build"),
        "NFR-SEC": ("Auth and RBAC component; HTTPS deployment; service-key ingestion; token tables", "authentication and role boundary tests"),
        "NFR-REL": ("Transactional repositories, durable events, pending match queue and retry workers", "notification and ingestion integration tests"),
        "NFR-AVAIL": ("Deployment nodes, Docker health checks, backup and restore design", "deployment guide and database backup tests"),
        "NFR-USE": ("Role-specific UI wireframes, responsive React client and explanations", "frontend routes and page components"),
        "NFR-MAIN": ("Layered components, explicit interfaces, services and repositories", "module boundaries and automated suites"),
        "NFR-DATA": ("Canonical catalog, variant identity, constraints, review queue and ERDs", "catalog hygiene and matching tests"),
        "NFR-AI": ("ML adapter boundary, MODEL_VERSIONS and confidence/limitations in UI", "forecast, trust and assistant contract tests"),
        "NFR-COMP": ("Browser client, REST/JSON APIs, CSV/PDF/XLSX interfaces and responsive layout", "frontend build and export tests"),
        "NFR-SCALE": ("Stateless API nodes, separate workers and independent storage nodes", "deployment topology and scheduler locks"),
        "NFR-ETH": ("Permitted public data flows, rate limiting, redaction and admin review", "scraper settings and contact redaction tests"),
        "NFR-DOC": ("Complete SDS, captions, explanations, data dictionary, traceability and editable sources", "document coverage checklist"),
    }
    for key, value in maps.items():
        if req_id.startswith(key):
            return value
    return ("Complete SDS design models", "Repository review")


def parse_erd_dictionary() -> list[tuple[str, str, str]]:
    text = (ROOT / "docs" / "diagrams" / "vextro-complete-erd.mmd").read_text(encoding="utf-8")
    result = []
    for match in re.finditer(r"^\s{4}([A-Z][A-Z0-9_]+)\s*\{\s*\n(.*?)^\s{4}\}", text, flags=re.M | re.S):
        table = match.group(1)
        fields = [re.sub(r"\s+", " ", line.strip()) for line in match.group(2).splitlines() if line.strip()]
        keys = [f for f in fields if " PK" in f or " FK" in f or " UK" in f]
        core = fields[:6]
        purpose = table.replace("_", " ").title()
        result.append((table.lower(), "; ".join(keys[:5]) or "; ".join(core[:3]), purpose))
    return result


def add_cover(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("AIR UNIVERSITY ISLAMABAD")
    set_run_font(r, 18, True, "000000", "Arial")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run("Department of Computer Science")
    set_run_font(r, 13, False, "000000", "Arial")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(34)
    r = p.add_run("CS373L Software Architecture and Design Lab")
    set_run_font(r, 13, True, "000000", "Arial")
    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.add_run("VEXTRO Software Design Specification")
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(26)
    r = subtitle.add_run("AI Powered Multi Platform E Commerce Market Intelligence and Decision Support System")
    set_run_font(r, 14, True, "17365D", "Arial")
    add_table(doc, ["Project Information", "Detail"], [
        ["Course", "CS373L Software Architecture and Design Lab"],
        ["Project", "VEXTRO"],
        ["Group ID", ""],
        ["Group members", "Muhammad Kashif Manzoor 231545\nJunaid Ali 230974\nAbdul Munim 233127"],
        ["Supervisor", "Mam Maryam Wardah"],
        ["Submission date", "23 November 2026"],
    ], [1.8, 4.6], 10)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(18)
    r = p.add_run("Prepared as the complete target design for the full VEXTRO project scope")
    set_run_font(r, 10.5, False, "667085", "Arial")


def add_report_content(doc: Document, f: dict[str, Path]) -> None:
    add_toc(doc)
    add_heading(doc, "List of Figures", 1, page_break=True)
    figure_rows = [
        ["Figure 3.1", "VEXTRO system architecture"], ["Figure 3.2", "VEXTRO component diagram"], ["Figure 3.3", "VEXTRO deployment diagram"],
        ["Figure 4.1", "VEXTRO use case diagram"], ["Figure 4.2", "VEXTRO class diagram"], ["Figure 4.3", "Search and comparison sequence"],
        ["Figure 4.4", "Price alert sequence"], ["Figure 4.5", "Listing ingestion sequence"], ["Figure 4.6", "Price alert activity"],
        ["Figure 4.7", "Marketplace ingestion activity"], ["Figure 4.8", "Pending product match state machine"],
        ["Figure 5.1", "Identity and catalog ER diagram"], ["Figure 5.2", "Price review and AI ER diagram"], ["Figure 5.3", "SME acquisition and operations ER diagram"],
        ["Figure 6.1", "Data flow context diagram"], ["Figure 6.2", "Data flow level 1 diagram"], ["Figure 7.1", "Human interface wireframes"],
    ]
    add_table(doc, ["Number", "Figure"], figure_rows, [1.2, 5.2], 9.5)

    add_heading(doc, "1 Introduction", 1, page_break=True)
    add_heading(doc, "1.1 Purpose", 2)
    add_para(doc, "This Software Design Specification defines the complete target design of VEXTRO, an AI-powered multi-platform e-commerce market intelligence and decision support system. It converts the approved project scope into architectural, behavioral, data and interface models that can guide implementation, integration, testing and final-year-project evaluation.")
    add_para(doc, "The design covers the complete project rather than only the modules currently implemented. It includes authentication, data acquisition, normalization, catalog and comparison, historical prices, alerts, review intelligence, price forecasting, recommendations, SME analytics, demand forecasting, trust verification, the shopping assistant, pricing advice, notifications, reporting and administration.")
    add_heading(doc, "1.2 Design Methodology and Process Model", 2)
    add_para(doc, "VEXTRO uses object-oriented analysis and design with UML as the main modeling notation. The architecture follows a layered client-server style: React provides presentation, FastAPI exposes application interfaces, domain services implement rules, repositories isolate persistence, and PostgreSQL stores transactional and analytical data. Scraping, alert evaluation, model inference and report generation run as background workloads so they do not block interactive requests.")
    add_para(doc, "The project follows an iterative and incremental process. Each iteration starts from traced requirements, updates the domain and interface models, implements one coherent vertical slice, and verifies it through API, service, scraper or frontend tests. This approach supports team integration while keeping the canonical product model and security boundaries stable.")
    add_heading(doc, "1.3 Stakeholders and Actors", 2)
    add_table(doc, ["Actor", "Responsibilities and goals"], [
        ["Visitor", "Understand the platform, search public catalog data, register and log in."],
        ["Consumer", "Search and compare products, view price and review intelligence, create alerts, use recommendations and the assistant."],
        ["SME user", "Manage a business catalog, import sales, monitor competitors, evaluate pricing scenarios, demand and reports."],
        ["Administrator", "Manage users, catalog data, listings, uncertain matches, scraping health, models and system status."],
        ["Scheduler", "Start recurring crawls, alert evaluation, delivery retries, digests and model or report jobs."],
        ["Marketplace", "Provide permitted public product, price, seller and review data."],
        ["Delivery and identity providers", "Support OAuth, email and Web Push interfaces without direct database access."],
    ], [1.45, 4.95], 9.4)

    add_heading(doc, "2 Requirements and Design Scope", 1, page_break=True)
    add_heading(doc, "2.1 Functional Scope", 2)
    add_table(doc, ["Requirement group", "Design coverage"], [
        ["Identity and access", "Registration, verification, password recovery, OAuth, JWT sessions and role boundaries."],
        ["Acquisition and normalization", "Scheduled marketplace collection, validation, product resolution and manual match review."],
        ["Consumer intelligence", "Search, comparison, history, alerts, forecasts, recommendations, review insights and assistant."],
        ["SME intelligence", "Business products, sales imports, competitor gaps, demand and reorder guidance, pricing scenarios and reports."],
        ["Administration", "Users, catalog, listings, scraper health, data quality, pending matches and model information."],
        ["Notifications and reporting", "In-app, email and Web Push delivery, preferences, retries, digests, PDF and Excel reports."],
    ], [1.65, 4.75], 9.4)
    add_heading(doc, "2.2 Non Functional Scope", 2)
    add_table(doc, ["Quality attribute", "Design response"], [
        ["Security", "Argon2 password hashes, signed access tokens, rotating hashed refresh tokens, RBAC, service-key ingestion and secret isolation."],
        ["Reliability", "Database transactions, idempotent event keys, retryable delivery records, durable pending-match review and non-destructive ingestion."],
        ["Performance", "Pagination, indexes, compact API contracts, independent workers and database query boundaries."],
        ["Maintainability", "Routers, schemas, services, repositories and models have separate responsibilities and shared naming."],
        ["Data quality", "Canonical products, exact variants, validation constraints, source timestamps, confidence scores and administrator review."],
        ["AI quality", "Versioned results, confidence and limitation fields, deterministic fallback and explicit model adapters."],
        ["Recovery", "Docker health checks, scheduled verified backups and restore drills."],
        ["Ethics and legality", "Permitted public data, robots and rate controls, contact redaction and no automatic purchasing."],
    ], [1.65, 4.75], 9.2)

    add_heading(doc, "3 Architectural Design", 1, page_break=True)
    add_para(doc, "The architecture is documented through three complementary views so that logical responsibilities, software interfaces and runtime placement can be assessed independently and then cross-checked.")
    add_table(doc, ["View", "Question answered", "Primary design concern"], [
        ["System architecture", "How is the complete solution divided into layers?", "Separation of presentation, APIs, domain logic, workers, data and external systems."],
        ["Component design", "Which components provide and require each interface?", "REST/JSON contracts, identity checks, repositories, model adapters and delivery providers."],
        ["Deployment design", "Where do the components and artifacts run?", "Network boundaries, independent scaling, persistent volumes, backups and external protocols."],
        ["Shared constraints", "What must remain consistent in every view?", "Role boundaries, exact product variants, durable observations, versioned intelligence and traceable names."],
    ], [1.45, 2.1, 2.85], 8.8)
    add_heading(doc, "3.1 System Architecture", 2)
    add_para(doc, "Figure 3.1 presents the high-level VEXTRO structure and the boundaries between interactive application work, background processing, storage and external systems.")
    add_landscape_figure(doc, f["architecture"], "Figure 3.1 System architecture diagram of VEXTRO")
    add_explanation(doc,
        "The diagram represents the complete target architecture of VEXTRO from browser presentation to marketplace acquisition, intelligence services and persistent storage.",
        "The presentation layer contains public, Consumer, SME and Administrator workspaces. FastAPI routers expose application interfaces, domain services enforce rules, repositories control persistence, and background workers run collection, inference, alert and report jobs.",
        "A layered client-server style fits the system because user-facing requests require clear security and transaction boundaries, while long-running scrapers and scheduled jobs need independent execution. Service and repository separation also supports testability and incremental team delivery.",
        "The same module names appear in the component, deployment, class, sequence and data models. ProductVariant, ProductListing, PriceAlert, PendingProductMatch and Organization keep the same meaning throughout the report.")

    add_heading(doc, "3.2 Component Design", 2)
    add_para(doc, "Figure 3.2 identifies the main deployable and logical components and labels the interfaces they provide or require.")
    add_landscape_figure(doc, f["component"], "Figure 3.2 Component diagram of VEXTRO with provided and required interfaces")
    add_explanation(doc,
        "The diagram represents how the web client, backend components, data stores and external services collaborate without crossing ownership boundaries.",
        "React UI and its API client require REST and JSON interfaces. FastAPI routers provide HTTP endpoints, Auth and RBAC provide identity checks, domain services provide business operations, repositories require PostgreSQL, and workers require marketplace, model and delivery interfaces.",
        "All protected behavior remains behind the FastAPI boundary. The browser never connects directly to PostgreSQL, secrets stay on backend or worker nodes, and secondary delivery channels run through a dispatcher and durable outbox records.",
        "The interfaces match the sequence messages and deployment protocols. The same domain services also own the entities listed in the class and ER diagrams.")

    add_heading(doc, "3.3 Deployment Design", 2)
    add_para(doc, "Figure 3.3 maps VEXTRO software artifacts to target runtime nodes. A demonstration deployment may co-locate these nodes, but the interfaces support independent scaling.")
    add_landscape_figure(doc, f["deployment"], "Figure 3.3 Deployment diagram of VEXTRO")
    add_explanation(doc,
        "The diagram represents the hardware and runtime nodes required for browser access, application execution, background processing, database persistence, artifact storage and external service integration.",
        "The client device runs the browser and React bundle. Nginx serves static assets and proxies API calls. Uvicorn workers host FastAPI, separate workers run Scrapy and scheduled jobs, PostgreSQL stores system data, and artifact storage holds models, reports and verified backups.",
        "The node boundaries allow the API and worker pools to scale separately. PostgreSQL is isolated behind the application network, while HTTPS, SMTP/TLS and VAPID Web Push define external communication.",
        "Every deployed component corresponds to a component in Figure 3.2 and a layer in Figure 3.1. Database entities in Section 5 remain owned by the PostgreSQL node.")

    add_heading(doc, "4 Design Models", 1, page_break=True)
    add_para(doc, "The design-model set follows the same vocabulary across behavioral and structural views. Together the models cover actors, domain structure, ordered messages, responsibility hand-offs and explicit lifecycle states.")
    add_table(doc, ["Model", "Purpose", "Consistency anchor"], [
        ["Use case", "Defines human and external actors plus complete system goals.", "Roles and requirement groups."],
        ["Class", "Defines core domain objects, important data and relationships.", "Entity and service names."],
        ["Sequence", "Shows three high-value request and background interaction paths.", "Component interfaces and operations."],
        ["Activity", "Shows responsibility hand-offs with swimlanes and decisions.", "Use cases and durable workflow rules."],
        ["State machine", "Defines permitted PendingProductMatch lifecycle transitions.", "Database state constraints and admin actions."],
    ], [1.25, 2.75, 2.4], 8.6)
    add_heading(doc, "4.1 Use Case Diagram", 2)
    add_para(doc, "Figure 4.1 shows the complete system boundary, its human actors and the external systems that start automated behavior.")
    add_landscape_figure(doc, f["use_case"], "Figure 4.1 Use case diagram of VEXTRO")
    add_explanation(doc,
        "The diagram represents how Visitors, Consumers, SME users, Administrators, the Scheduler, marketplaces and delivery providers interact with the complete VEXTRO scope.",
        "Public and Consumer use cases cover identity, discovery, comparison, history, alerts, assistant and review intelligence. SME use cases cover business products, sales, competitors and pricing. Administrator and automated use cases cover governance, collection, matching, AI results and delivery.",
        "Role-specific use cases keep authorization visible at design time. Automated collection and notification use cases have external actors because they start outside an interactive user request.",
        "Use case names match component services, sequence diagrams, UI wireframes and requirements IDs in the traceability matrix.")
    add_heading(doc, "4.1.1 Main Use Case Descriptions", 3)
    add_table(doc, ["Use case", "Primary actor", "Short description and result"], [
        ["UC VIS 02 Register Account", "Visitor", "The visitor submits verified identity data, selects Consumer or SME access, verifies email and receives an account."],
        ["UC CONS 01 Search Products", "Consumer", "The user filters the canonical catalog and receives paginated products with current marketplace offers."],
        ["UC CONS 03 Compare Marketplace Listings", "Consumer", "The system compares offers for the same exact variant and identifies the lowest current price with source context."],
        ["UC CONS 05 Create Price Alert", "Consumer", "The user selects a canonical product or listing and stores a positive PKR target for later evaluation."],
        ["UC CONS 08 View Buying Guidance", "Consumer", "The system combines history, forecast coverage and the user's target to return Buy, Wait or Insufficient Data with reasons."],
        ["UC SME 04 Import Sales Data", "SME user", "The user uploads a validated CSV; the system stores the import, accepted records and row-level errors."],
        ["UC SME 07 Use Pricing Advisor", "SME user", "The user tests a proposed price and receives competitor gap, revenue and margin impact estimates."],
        ["UC ADMIN 03 Resolve Product Matches", "Administrator", "The administrator assigns or dismisses an uncertain listing and may replay the approved payload."],
        ["UC AUTO 01 Scheduled Data Acquisition", "Scheduler", "The scheduler starts configured spiders, records run metrics and submits validated items through the ingestion API."],
        ["UC AUTO 02 Evaluate Price Alerts", "Scheduler", "A new price observation triggers target evaluation and durable notification events without duplicate delivery."],
        ["UC AUTO 03 Generate AI Results", "Scheduler or service", "A versioned adapter stores forecasts, analyses or recommendations with confidence and model metadata."],
    ], [1.7, 1.15, 3.55], 8.6)

    add_heading(doc, "4.2 Class Diagram", 2)
    add_para(doc, "Figure 4.2 focuses on the main domain classes whose identities and relationships drive comparison, alerts, SME intelligence and data-quality review.")
    add_landscape_figure(doc, f["class"], "Figure 4.2 Class diagram of the main VEXTRO domain classes")
    add_explanation(doc,
        "The diagram represents the central object model used by the application services and persistent data model.",
        "User owns PriceAlert objects. CanonicalProduct contains ProductVariant objects; each variant has ProductListing objects, and each listing records PriceHistory. Organization owns BusinessProduct objects, while PendingProductMatch proposes or assigns a ProductVariant.",
        "The variant layer prevents misleading comparisons between storage, memory, model or category variants. The domain methods place behavior near the entities they govern while service classes coordinate transactions and external calls.",
        "Class names, keys and multiplicities match the ER diagrams. Sequence messages call operations that appear in this class model or its corresponding services.")

    for section_no, key, title, caption, rep, elems, dec, cons in [
        ("4.3", "seq_compare", "Sequence Diagram for Search and Comparison", "Figure 4.3 Sequence diagram for product search and comparison", "The diagram represents the ordered request and response messages used when a Consumer searches the catalog and compares normalized offers.", "The Consumer and React UI call Catalog API operations. Comparison Service reads canonical products, exact variants and listings from PostgreSQL and returns a presentation-ready response.", "Comparison occurs through ProductVariant identity rather than title-only matching. This decision prevents apples-to-oranges results and keeps the API response deterministic.", "The participants match the presentation, application, service and data layers in Figure 3.1 and the ProductVariant and ProductListing classes in Figure 4.2."),
        ("4.4", "seq_alert", "Sequence Diagram for Price Alert Notification", "Figure 4.4 Sequence diagram for price alert creation and notification", "The diagram represents both the synchronous creation of a target-price alert and its later asynchronous trigger after a new price observation.", "Alert API authorizes the Consumer, Price Alert Service validates the target, PostgreSQL stores the active alert, and Notification Dispatcher delivers the committed event.", "The design commits the price and event before attempting email or push delivery. A transport failure therefore cannot roll back market data or the in-app alert.", "The same PriceAlert, notification event and delivery entities appear in Figures 4.2, 4.6 and 5.2."),
        ("4.5", "seq_ingest", "Sequence Diagram for Listing Ingestion and Matching", "Figure 4.5 Sequence diagram for listing ingestion and product matching", "The diagram represents one marketplace item from scheduled collection through exact-variant resolution, durable storage or administrator review.", "Scheduler starts Scrapy, the spider posts a normalized payload, Ingestion API verifies the service key, Matching Service queries catalog mappings, and Administrator resolves uncertain items.", "Only high-confidence or approved mappings create or update ProductListing and PriceHistory records. Low-confidence records remain isolated in PendingProductMatch.", "The sequence uses the same ingestion interfaces as Figure 3.2, the same state values as Figure 4.8 and the same tables as Figures 5.1 and 5.3."),
    ]:
        add_heading(doc, f"{section_no} {title}", 2)
        add_para(doc, rep)
        add_landscape_figure(doc, f[key], caption)
        add_explanation(doc, rep, elems, dec, cons)

    add_heading(doc, "4.6 Activity Diagram for Price Alerts", 2)
    add_para(doc, "Figure 4.6 models the complete workflow across Consumer, UI, API, worker and delivery responsibilities.")
    add_landscape_figure(doc, f["activity_alert"], "Figure 4.6 Activity diagram for price alert creation and delivery")
    add_explanation(doc, "The diagram represents the activity flow from target entry to alert evaluation and multi-channel notification.", "Swimlanes identify which role validates input, stores the alert, evaluates a new price and sends the event. The decision node separates unmet targets from triggered alerts.", "Alert evaluation runs after a durable price observation. The alert remains active when the target is not reached and becomes triggered only through one transactional service path.", "The activities correspond to the messages in Figure 4.4 and the PriceAlert and notification entities in Figures 4.2 and 5.2.")

    add_heading(doc, "4.7 Activity Diagram for Marketplace Ingestion", 2)
    add_para(doc, "Figure 4.7 models the acquisition workflow and uses swimlanes to distinguish automation from administrator judgment.")
    add_landscape_figure(doc, f["activity_ingest"], "Figure 4.7 Activity diagram for marketplace ingestion and match review")
    add_explanation(doc, "The diagram represents a scheduled marketplace crawl, payload validation, product matching and the review path for uncertain records.", "Scheduler, Scraper, Ingestion API, Matching Service and Administrator lanes show the owner of every action. The confidence decision sends safe records to upsert and ambiguous records to review.", "The process uses a durable review queue rather than guessing a product variant. Administrator approval creates a reusable mapping and replays the original listing payload.", "The activities match the sequence in Figure 4.5, the state machine in Figure 4.8 and the acquisition tables in Figure 5.3.")

    add_heading(doc, "4.8 State Machine Diagram", 2)
    add_para(doc, "Figure 4.8 uses the PendingProductMatch object because its lifecycle has explicit states, events and terminal outcomes.")
    add_landscape_figure(doc, f["state"], "Figure 4.8 State machine diagram for a pending product match")
    add_explanation(doc, "The diagram represents the lifecycle of an ambiguous marketplace item that cannot safely enter the canonical catalog automatically.", "Pending stores the original payload and suggestion. Administrator assignment moves it to Resolved, a successful replay moves it to Replayed, and an irrelevant or invalid item moves to Dismissed.", "Replay failure preserves the resolved assignment so the payload can be retried without losing administrator work. Terminal states separate successful ingestion from intentional dismissal.", "The state names match database constraints and the ingestion activity, sequence and administrator use cases.")

    add_heading(doc, "5 Data Design", 1, page_break=True)
    add_heading(doc, "5.1 Entity Relationship Design", 2)
    add_para(doc, "The complete target data model is split across Figures 5.1 to 5.3 to preserve print readability. Together they form one PostgreSQL schema connected through users, product variants, listings, organizations and model versions.")
    add_table(doc, ["ER view", "Owned data", "Cross-domain identifiers"], [
        ["Identity and catalog", "Accounts, roles, refresh tokens, taxonomy, products, variants, marketplaces, sellers and listings.", "user_id, canonical_product_id, product_variant_id and listing_id"],
        ["Price, review and AI", "Historical prices, alerts, forecasts, review analyses, trust, assistant history and notifications.", "user_id, listing_id, seller_id and model_version_id"],
        ["SME, acquisition and operations", "Organizations, business products, sales, competitors, pricing, scrape health, pending matches and reports.", "organization_id, business_product_id and product_variant_id"],
    ], [1.45, 3.0, 1.95], 8.4)
    for key, caption, intro, details in [
        ("erd_core", "Figure 5.1 ER diagram for identity and the canonical product catalog", "Figure 5.1 covers identity, roles, categories, brands, exact variants, platforms, sellers, listings and images.", "It establishes the stable catalog identifiers reused by search, comparison, price history, alerts, reviews and SME modules."),
        ("erd_intelligence", "Figure 5.2 ER diagram for price, review and AI intelligence", "Figure 5.2 covers observed prices, alerts, forecasts, reviews, trust, assistant history and multi-channel notifications.", "Analytical outputs retain their model or method version, while notification events and deliveries preserve idempotent multi-channel processing."),
        ("erd_sme", "Figure 5.3 ER diagram for SME, acquisition and operational data", "Figure 5.3 covers organizations, business products, sales, pricing, acquisition monitoring, pending matches and reports.", "Tenant ownership is explicit, uncertain marketplace records remain isolated, and generated reports retain the requesting user and organization."),
    ]:
        add_para(doc, intro)
        add_para(doc, details)
        add_landscape_figure(doc, f[key], caption)
    add_explanation(doc,
        "The three ER views represent one normalized target database for the complete VEXTRO project.",
        "Identity tables enforce accounts and roles. Catalog tables separate real products, exact variants and marketplace listings. Intelligence tables preserve time-series and model outputs. SME tables preserve tenant ownership, sales, competitor and pricing records.",
        "The design prefers immutable observations and versioned analyses over overwriting historical evidence. Foreign keys, unique constraints and check constraints protect identity, price, state and ownership rules.",
        "Entity names remain consistent with class names, use cases, component responsibilities and traceability entries. Cross-domain links use stable keys such as user_id, product_variant_id, listing_id and organization_id.")

    add_heading(doc, "5.2 Database Data Dictionary", 2)
    dictionary = parse_erd_dictionary()
    if not dictionary:
        dictionary = [("users", "PK id; UK email", "Registered accounts"), ("product_listings", "PK id; FK product_variant_id", "Marketplace offers")]
    add_table(doc, ["Table", "Key fields", "Purpose"], [[a, b, c] for a, b, c in dictionary], [1.65, 2.8, 2.0], 7.7)
    add_heading(doc, "5.3 Integrity and Retention Rules", 2)
    add_bullets(doc, [
        "A canonical product contains one or more exact variants; listings attach to a variant rather than directly to a display title.",
        "Every accepted price creates or updates the current listing and appends a historical observation with a source timestamp.",
        "A price alert targets exactly one canonical product or one listing and must use a positive amount and three-character currency code.",
        "Low-confidence matches remain in pending_product_matches until an Administrator resolves or dismisses them.",
        "Model outputs record a version or method identifier, confidence or coverage and the creation time so results remain explainable.",
        "Notification event keys and delivery records prevent duplicate secondary-channel delivery during retries.",
    ])

    add_heading(doc, "6 Data Flow Design", 1, page_break=True)
    add_para(doc, "The optional data-flow views are included to make system boundaries and data ownership easier to review. The context view treats VEXTRO as one process; the Level 1 view decomposes it without changing the external actors or stores.")
    add_table(doc, ["Flow rule", "Application in VEXTRO"], [
        ["Validated boundaries", "Every external input crosses a defined API, authentication check and schema validation step."],
        ["Store ownership", "Processes read or write their owned logical store through services and repositories."],
        ["Durable evidence", "Prices, review inputs, model results, notifications and reports preserve timestamps or versions."],
        ["No direct external database access", "Browsers, marketplaces and providers communicate only through permitted interfaces."],
    ], [1.8, 4.6], 8.8)
    add_heading(doc, "6.1 Context Data Flow Diagram", 2)
    add_para(doc, "Figure 6.1 treats VEXTRO as one process and identifies all external data flows.")
    add_landscape_figure(doc, f["dfd_context"], "Figure 6.1 Context data flow diagram of VEXTRO")
    add_explanation(doc, "The diagram represents the complete boundary of data entering and leaving VEXTRO.", "Consumers and SME users submit queries, targets, products and sales. Administrators submit governance actions. Marketplaces provide permitted listings and reviews. Providers exchange identity and delivery data.", "All external flows cross application interfaces and validation. No actor reads internal stores directly.", "The external actors match the use case diagram and the interfaces match the component and deployment diagrams.")
    add_heading(doc, "6.2 Level 1 Data Flow Diagram", 2)
    add_para(doc, "Figure 6.2 decomposes VEXTRO into six main processes and five logical data stores.")
    add_landscape_figure(doc, f["dfd_level1"], "Figure 6.2 Level 1 data flow diagram of VEXTRO")
    add_explanation(doc, "The diagram represents how identity, catalog, acquisition, intelligence, SME and notification processes exchange validated data.", "Each process reads or writes the store it owns. Catalog facts feed intelligence, and intelligence or SME outcomes produce notification and report events.", "The design keeps data ownership clear and avoids direct cross-store mutation. Processes collaborate through stable identifiers and service contracts.", "The stores correspond to grouped entities in Section 5 and the processes correspond to components in Figure 3.2.")

    add_heading(doc, "7 Human Interface Design", 1, page_break=True)
    add_para(doc, "The interface design converts the role model into one responsive shell with task-specific navigation, clear evidence around analytical results and consistent status feedback.")
    add_table(doc, ["Workspace", "Primary tasks", "Information emphasis"], [
        ["Consumer", "Search, compare, history, alerts, recommendations and assistant questions.", "Current offer, source, timestamp, trend, explanation and next action."],
        ["SME", "Business products, sales import, competitor gaps, demand, pricing and reports.", "Revenue, margin, stock, confidence, scenario assumptions and export status."],
        ["Administrator", "Users, catalog, listings, pending matches, scrapers, data quality and models.", "Health, ownership, audit evidence, exceptions and safe corrective action."],
    ], [1.25, 2.6, 2.55], 8.5)
    add_heading(doc, "7.1 Role Based Interface Model", 2)
    add_para(doc, "VEXTRO uses one responsive React shell with role-specific navigation. Public pages remain available to all visitors; protected pages require a valid session and the allowed backend role. Figure 7.1 shows the principal desktop information layouts.")
    add_landscape_figure(doc, f["ui"], "Figure 7.1 Role based Consumer SME and Administrator wireframes")
    add_explanation(doc, "The diagram represents the primary information hierarchy for Consumer, SME and Administrator workspaces.", "Each screen uses persistent navigation, a page title, summary metrics, a main analytical area and an action or explanation area. Consumer screens emphasize products and alerts, SME screens emphasize business decisions, and Administrator screens emphasize control and health.", "A shared shell reduces learning effort while role-specific navigation prevents accidental exposure of unauthorized functions. Data charts stay near the filters and timestamps that explain them.", "Screen names match the use cases and frontend routes. The displayed modules consume the REST interfaces and entities already defined in earlier sections.")
    add_heading(doc, "7.2 Interface Standards", 2)
    add_bullets(doc, [
        "Use white or light-gray surfaces, dark navy headings, purple primary actions, green success, orange warning and red risk states.",
        "Show the latest source timestamp, data coverage and model limitations beside market or AI guidance.",
        "Keep keyboard focus, form labels, error messages and responsive layouts accessible on common desktop and mobile widths.",
        "Hide role-inappropriate navigation for usability, but enforce every permission again in FastAPI dependencies.",
        "Do not present advisory forecasts, trust scores or pricing simulations as guaranteed outcomes.",
    ])

    add_heading(doc, "8 Requirements Traceability Matrix", 1, page_break=True)
    add_para(doc, "The traceability matrix maps every documented functional and non-functional requirement to design elements and repository evidence. Design coverage includes complete target modules even when a trained model or production integration still requires later implementation evidence.")
    requirements = parse_requirements(ROOT / "docs" / "requirements" / "functional-requirements.md")
    requirements += parse_requirements(ROOT / "docs" / "requirements" / "non-functional-requirements.md")
    rows = []
    for req_id, text in requirements:
        design, evidence = requirement_mapping(req_id)
        summary = text[:170] + ("..." if len(text) > 170 else "")
        rows.append([req_id, summary, design, evidence])
    add_table(doc, ["Requirement", "Requirement summary", "Design elements", "Verification evidence"], rows, [1.05, 2.15, 2.0, 1.55], 7.1)

    add_heading(doc, "9 Design Consistency and Verification", 1, page_break=True)
    add_heading(doc, "9.1 Cross Diagram Consistency", 2)
    add_table(doc, ["Concept", "Consistent use across models"], [
        ["User and roles", "Visitor, Consumer, SME and Administrator actors map to User and Role classes, identity tables, route guards and RBAC components."],
        ["Canonical catalog", "CanonicalProduct, ProductVariant and ProductListing appear in classes, comparison sequences, catalog components, ERDs and DFD stores."],
        ["Price intelligence", "PriceHistory and PriceAlert connect ingestion, sequences, activity, notifications, UI, ERD and requirements."],
        ["Product matching", "Matching Service, PendingProductMatch, administrator review, state transitions and ingestion diagrams use the same terms."],
        ["SME ownership", "Organization and BusinessProduct govern sales, competitors, pricing, reports, UI and database relationships."],
        ["Notification delivery", "Dispatcher, durable events, deliveries, in-app records, SMTP and Web Push use one transactional event flow."],
    ], [1.6, 4.8], 9.2)
    add_heading(doc, "9.2 Repository Verification Snapshot", 2)
    add_para(doc, "The design was cross-checked against the repository structure, FastAPI routers, SQLAlchemy models and migrations, React routes and page components, Scrapy spiders and scheduling, requirements documents and automated test suites on 23 November 2026.")
    add_table(doc, ["Check", "Observed result", "Design implication"], [
        ["Scraper automated suite", "478 tests passed", "Acquisition, parsing, normalization and scheduling names were retained in the design."],
        ["Frontend production build", "722 modules transformed and build completed", "React deployment and role-based page structure are valid design targets."],
        ["Frontend lint", "One existing no-undef finding in frontend/vite.config.js for process", "This local configuration issue does not change the architectural model."],
        ["Backend automated suite", "One existing failure in admin user search and role filtering; remaining suite completed", "Administrator search behavior requires repair, but the Admin API and RBAC design remain in scope."],
        ["Database and code review", "Model, migration and repository names reviewed", "ER and class models use repository-aligned identifiers and target-schema extensions for full project scope."],
    ], [1.7, 2.1, 2.6], 8.7)
    add_heading(doc, "9.3 Submission Checklist", 2)
    add_table(doc, ["Requirement", "Coverage"], [
        ["Nine mandatory diagram types", "Use case, architecture, class, sequence, activity, state machine, component, deployment and ER diagrams included."],
        ["Two or three sequence use cases", "Search and comparison, price alerts, and listing ingestion included."],
        ["Swimlane activity models", "Price alert and marketplace ingestion workflows included."],
        ["Written explanation after each diagram", "Representation, main elements, design decisions and consistency explained for every diagram type."],
        ["Numbered captions and in-text references", "All figures use chapter-based captions and are referenced in the surrounding text."],
        ["Data dictionary", "Complete target entity dictionary included."],
        ["Requirements traceability", "All FR and NFR identifiers mapped to design and verification evidence."],
        ["Optional DFD and UI mockups", "Context and Level 1 DFDs plus role-based wireframes included."],
        ["Editable source files", "Combined and individual diagrams.net files included in the source package."],
    ], [2.3, 4.1], 9.2)

    add_heading(doc, "10 Conclusion", 1, page_break=True)
    add_para(doc, "This SDS provides one consistent design baseline for the complete VEXTRO project. The architecture separates interactive, background and external responsibilities; the UML models explain static structure and runtime behavior; the data design preserves canonical identity and historical evidence; the interface model keeps role boundaries visible; and the traceability matrix connects each requirement to design and verification evidence.")
    add_para(doc, "The editable diagrams are intended to remain the design source of truth. When implementation changes a module boundary, entity, interface or state, the corresponding diagrams and traceability entries should be updated in the same iteration.")
    add_heading(doc, "References", 1)
    add_bullets(doc, [
        "Air University Department of Computer Science. CS373L Software Architecture and Design Lab Semester Project Brief. 2026.",
        "VEXTRO repository requirements, architecture, use-case, database, deployment and interface design documents. Reviewed 23 November 2026.",
        "Object Management Group. Unified Modeling Language UML Version 2.5.1.",
        "diagrams.net. Editable diagram source format used for the submitted UML and architecture models.",
    ])


def build_docx(figures: dict[str, Path]) -> None:
    doc = Document()
    configure_doc(doc)
    add_header_footer(doc.sections[0])
    doc.sections[0].different_first_page_header_footer = True
    add_cover(doc)
    add_report_content(doc, figures)
    doc.save(DOCX_OUT)


def package_sources() -> None:
    readme = SOURCES / "README.txt"
    readme.write_text(
        "VEXTRO CS373L editable diagram sources\n\n"
        "Open any .drawio file in https://app.diagrams.net or the diagrams.net desktop application.\n"
        "VEXTRO_SAD_All_Diagrams.drawio contains every figure as a separate editable page.\n"
        "Individual files are provided for separate submission or revision.\n",
        encoding="utf-8",
    )
    with zipfile.ZipFile(SOURCE_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(SOURCES.glob("*")):
            zf.write(path, arcname=path.name)


def main() -> None:
    ensure_dirs()
    figures = create_figures()
    create_drawio_sources()
    package_sources()
    build_docx(figures)
    print(DOCX_OUT)
    print(SOURCE_ZIP)


if __name__ == "__main__":
    main()
