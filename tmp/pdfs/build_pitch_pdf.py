from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(r"C:\Users\Akshita\Documents\GitHub\Orbital-Sentinel")
OUTPUT = ROOT / "output" / "pdf" / "Orbital-Sentinel-Hinglish-Judge-Pitch.pdf"
SCREENSHOT = Path(
    r"C:\Users\Akshita\.codex\visualizations\2026\12\23\01a2a3f7-d898-7c71-b628-c98b9d77d390\orbital-command-fixed.png"
)

NAVY = colors.HexColor("#06131D")
INK = colors.HexColor("#102331")
SLATE = colors.HexColor("#526A78")
CYAN = colors.HexColor("#00CFE8")
MAGENTA = colors.HexColor("#F2386B")
AMBER = colors.HexColor("#E7A82E")
GREEN = colors.HexColor("#0EAD86")
LIGHT = colors.HexColor("#EEF5F7")
PALE_CYAN = colors.HexColor("#E7F9FC")
PALE_MAGENTA = colors.HexColor("#FCEAF0")
PALE_AMBER = colors.HexColor("#FFF6E2")
WHITE = colors.white


pdfmetrics.registerFont(TTFont("Segoe", r"C:\Windows\Fonts\segoeui.ttf"))
pdfmetrics.registerFont(TTFont("Segoe-Semibold", r"C:\Windows\Fonts\seguisb.ttf"))
pdfmetrics.registerFont(TTFont("Segoe-Bold", r"C:\Windows\Fonts\segoeuib.ttf"))

styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        name="CoverEyebrow",
        fontName="Segoe-Semibold",
        fontSize=10,
        leading=14,
        textColor=CYAN,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
)
styles.add(
    ParagraphStyle(
        name="CoverTitle",
        fontName="Segoe-Bold",
        fontSize=34,
        leading=38,
        textColor=WHITE,
        alignment=TA_CENTER,
        spaceAfter=12,
    )
)
styles.add(
    ParagraphStyle(
        name="CoverSub",
        fontName="Segoe",
        fontSize=15,
        leading=22,
        textColor=colors.HexColor("#B7D4DE"),
        alignment=TA_CENTER,
        spaceAfter=18,
    )
)
styles.add(
    ParagraphStyle(
        name="H1x",
        fontName="Segoe-Bold",
        fontSize=23,
        leading=28,
        textColor=INK,
        spaceAfter=8,
    )
)
styles.add(
    ParagraphStyle(
        name="H2x",
        fontName="Segoe-Bold",
        fontSize=14,
        leading=18,
        textColor=INK,
        spaceBefore=7,
        spaceAfter=5,
    )
)
styles.add(
    ParagraphStyle(
        name="Bodyx",
        fontName="Segoe",
        fontSize=10.2,
        leading=15,
        textColor=INK,
        spaceAfter=6,
    )
)
styles.add(
    ParagraphStyle(
        name="Smallx",
        fontName="Segoe",
        fontSize=8.4,
        leading=12,
        textColor=SLATE,
    )
)
styles.add(
    ParagraphStyle(
        name="Scriptx",
        fontName="Segoe",
        fontSize=11,
        leading=16.2,
        textColor=INK,
    )
)
styles.add(
    ParagraphStyle(
        name="Labelx",
        fontName="Segoe-Bold",
        fontSize=8.2,
        leading=10,
        textColor=WHITE,
        alignment=TA_CENTER,
    )
)
styles.add(
    ParagraphStyle(
        name="QuoteBig",
        fontName="Segoe-Semibold",
        fontSize=15,
        leading=22,
        textColor=INK,
        alignment=TA_CENTER,
    )
)


def page_header_footer(canvas, doc):
    canvas.saveState()
    width, height = A4
    if doc.page == 1:
        canvas.setFillColor(NAVY)
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        canvas.setStrokeColor(colors.HexColor("#0A3A49"))
        canvas.setLineWidth(1)
        for radius in (28 * mm, 42 * mm, 58 * mm):
            canvas.circle(width / 2, height * 0.72, radius, fill=0, stroke=1)
        canvas.setFillColor(CYAN)
        canvas.circle(width / 2 + 52 * mm, height * 0.72, 2.2 * mm, fill=1, stroke=0)
        canvas.setStrokeColor(MAGENTA)
        canvas.setLineWidth(1.4)
        canvas.line(width / 2 - 56 * mm, height * 0.72 - 12 * mm, width / 2 + 55 * mm, height * 0.72 + 1 * mm)
    else:
        canvas.setFillColor(NAVY)
        canvas.rect(0, height - 15 * mm, width, 15 * mm, fill=1, stroke=0)
        canvas.setFont("Segoe-Bold", 8)
        canvas.setFillColor(WHITE)
        canvas.drawString(18 * mm, height - 9.5 * mm, "ORBITAL SENTINEL")
        canvas.setFont("Segoe", 7.4)
        canvas.setFillColor(colors.HexColor("#A9CBD5"))
        canvas.drawRightString(width - 18 * mm, height - 9.5 * mm, "HINGLISH JUDGE PITCH PLAYBOOK")
        canvas.setStrokeColor(CYAN)
        canvas.setLineWidth(1.2)
        canvas.line(18 * mm, height - 16.2 * mm, 56 * mm, height - 16.2 * mm)

    canvas.setFont("Segoe", 7.2)
    canvas.setFillColor(SLATE if doc.page != 1 else colors.HexColor("#8FB0BB"))
    canvas.drawString(18 * mm, 10 * mm, "PS-02 | Synthetic, uncertainty-aware demonstration")
    canvas.drawRightString(width - 18 * mm, 10 * mm, f"{doc.page:02d}")
    canvas.restoreState()


def title(text, kicker=None):
    parts = []
    if kicker:
        parts.append(Paragraph(kicker.upper(), ParagraphStyle(
            "Kicker", parent=styles["Smallx"], fontName="Segoe-Bold", textColor=CYAN, spaceAfter=3
        )))
    parts.append(Paragraph(text, styles["H1x"]))
    return parts


def body(text):
    return Paragraph(text, styles["Bodyx"])


def bullets(items, color=CYAN):
    rows = []
    for item in items:
        rows.append([
            Paragraph("&gt;", ParagraphStyle("BulletMark", parent=styles["Bodyx"], fontName="Segoe-Bold", textColor=color, spaceAfter=0)),
            Paragraph(item, styles["Bodyx"]),
        ])
    table = Table(rows, colWidths=[5 * mm, 157 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    return table


def callout(text, kind="cyan"):
    palette = {
        "cyan": (PALE_CYAN, CYAN),
        "magenta": (PALE_MAGENTA, MAGENTA),
        "amber": (PALE_AMBER, AMBER),
        "dark": (NAVY, CYAN),
    }
    bg, stroke = palette[kind]
    text_color = WHITE if kind == "dark" else INK
    p = Paragraph(text, ParagraphStyle(
        f"Callout-{kind}", parent=styles["Bodyx"], fontName="Segoe-Semibold",
        fontSize=10.5, leading=15.5, textColor=text_color, alignment=TA_LEFT, spaceAfter=0
    ))
    t = Table([[p]], colWidths=[166 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("BOX", (0, 0), (-1, -1), 0.8, stroke),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def script_box(text, label="SAY", color=CYAN):
    label_cell = Paragraph(label, styles["Labelx"])
    speech = Paragraph(text, styles["Scriptx"])
    t = Table([[label_cell, speech]], colWidths=[18 * mm, 148 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), color),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#F7FAFB")),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#CADAE0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 4),
        ("RIGHTPADDING", (0, 0), (0, 0), 4),
        ("LEFTPADDING", (1, 0), (1, 0), 10),
        ("RIGHTPADDING", (1, 0), (1, 0), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return t


def action_box(text):
    return script_box(text, label="DO", color=MAGENTA)


def mini_table(headers, rows, widths=None):
    data = [[Paragraph(h, ParagraphStyle("TH", parent=styles["Smallx"], fontName="Segoe-Bold", textColor=WHITE)) for h in headers]]
    for row in rows:
        data.append([Paragraph(str(value), styles["Smallx"]) for value in row])
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C7D7DD")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#F5F8F9")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def section_page(story, heading, kicker=None):
    story.extend(title(heading, kicker))


def new_page(story):
    story.append(PageBreak())


doc = SimpleDocTemplate(
    str(OUTPUT),
    pagesize=A4,
    rightMargin=18 * mm,
    leftMargin=18 * mm,
    topMargin=23 * mm,
    bottomMargin=17 * mm,
    title="Orbital Sentinel Hinglish Judge Pitch",
    author="Orbital Sentinel Team",
    subject="Simple one-on-one hackathon presentation and rehearsal script",
)

story = []

# Cover
story.append(Spacer(1, 63 * mm))
story.append(Paragraph("NEXATHON 2026 | PS-02", styles["CoverEyebrow"]))
story.append(Paragraph("ORBITAL SENTINEL", styles["CoverTitle"]))
story.append(Paragraph("Simple Hinglish Judge Pitch Playbook", styles["CoverSub"]))
story.append(Spacer(1, 23 * mm))
story.append(callout(
    '"Space mein danger rukta nahi hai - sirf hamari information ruk jaati hai."',
    "dark",
))
story.append(Spacer(1, 13 * mm))
story.append(Paragraph(
    "A complete one-on-one script for the 30-second cinematic opening, live dashboard demonstration, measurable proof, judge questions and final close.",
    ParagraphStyle("CoverNote", parent=styles["CoverSub"], fontSize=10.5, leading=16, textColor=colors.HexColor("#A9C7D0")),
))
story.append(Spacer(1, 9 * mm))
story.append(Paragraph("TARGET DELIVERY: 6 MINUTES + Q&A", styles["CoverEyebrow"]))

# Page 2
new_page(story)
section_page(story, "The one story judges should remember", "Presentation strategy")
story.append(body("Do not present Orbital Sentinel as a list of technical features. Present it as one human decision problem: ground control must make a time-sensitive decision while its information is noisy, delayed or missing."))
story.append(Spacer(1, 2 * mm))
story.append(callout(
    '"Orbital Sentinel shows what ground control knows, how confidently it knows it, and when that knowledge is no longer safe to trust."',
    "cyan",
))
story.append(Paragraph("Your complete story", styles["H2x"]))
story.append(mini_table(
    ["STEP", "WHAT THE JUDGE SHOULD FEEL"],
    [
        ["1. Consequence", "A small debris fragment can threaten an important satellite."],
        ["2. Hidden problem", "The threat is harder because observations are noisy and communication can fail."],
        ["3. Operator dilemma", "The object keeps moving while ground knowledge becomes old."],
        ["4. Our solution", "Validate evidence, estimate state and uncertainty, then assess the encounter."],
        ["5. Proof", "Show raw vs filtered RMSE, size interval and communication delay."],
        ["6. Trust", "Every alert has reasons, evidence and timestamps."],
    ],
    [34 * mm, 132 * mm],
))
story.append(Paragraph("Official PS-02 requirements covered", styles["H2x"]))
story.append(bullets([
    "Simulated satellite observation and ground-station system.",
    "Several objects, noisy observations and an interrupted communication link.",
    "Relative speed, trajectory with uncertainty and debris size range.",
    "Potential conjunction risk plus measurable tracking error, size uncertainty and communication delay.",
]))

# Page 3
new_page(story)
section_page(story, "30-second cinematic opening", "0:00 - 0:30")
story.append(action_box("Play the finished 30-second video full-screen. Do not speak over the first impact. Let the impact, rewind, blackout and Orbital Sentinel reveal complete."))
story.append(Spacer(1, 3 * mm))
story.append(mini_table(
    ["TIME", "VISUAL", "MESSAGE"],
    [
        ["0-7 s", "Satellite and debris impact", "A small fragment can cause serious mission damage."],
        ["7-12 s", "Impact rewinds", "The incident was not completely sudden."],
        ["12-20 s", "Signal loss and frozen ground estimate", "The object moves; ground knowledge stops."],
        ["20-27 s", "Recovery, tracks and warning", "Evidence can be rebuilt and assessed."],
        ["27-30 s", "Orbital Sentinel logo", "Reveal the product only after the need is clear."],
    ],
    [20 * mm, 62 * mm, 84 * mm],
))
story.append(Paragraph("Your first words after the video", styles["H2x"]))
story.append(script_box(
    '"Aapne video mein final consequence dekha. Lekin hamara focus blast par nahi hai. Hamara focus un warning signs par hai jo impact se pehle available the - noisy observations, missing information aur communication failure."'
))
story.append(Spacer(1, 2 * mm))
story.append(script_box(
    '"Ab hum apne working prototype par live demonstrate karenge ki Orbital Sentinel in warning signs ko visible, measurable aur explainable kaise banata hai."'
))
story.append(Spacer(1, 4 * mm))
story.append(callout(
    "Scientific note: call the video an illustrative scenario. Do not say that the prototype prevents a collision. It provides earlier, clearer and evidence-backed awareness.",
    "amber",
))

# Page 4
new_page(story)
section_page(story, "Explain the problem like a road situation", "0:30 - 1:15")
story.append(script_box(
    '"Is problem ko ek simple road example se samajhte hain. Imagine kijiye do cars fog mein high speed par move kar rahi hain. Humein unki exact position clearly nahi dikh rahi. Sensors se approximate readings aa rahi hain, lekin woh perfect nahi hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Ab agar communication connection bhi band ho jaye, toh control room ko latest location milna stop ho jayega. Lekin cars move karna band nahi karengi."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Space mein bhi similar problem hoti hai. Active satellites ke around broken satellites aur rocket parts move karte hain, jinhe space debris kehte hain. Observations noisy, delayed, missing ya incomplete ho sakti hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    '"Main problem ye hai: incomplete aur noisy information ke basis par, communication failure ke time bhi, dangerous close approach ko timely aur explainable way mein kaise identify karein?"',
    "magenta",
))
story.append(Paragraph("What the judge must understand", styles["H2x"]))
story.append(bullets([
    "Debris itself is only half the problem.",
    "The other half is whether ground control has fresh and trustworthy information.",
    "Old information can look precise even when confidence has already fallen.",
]))

# Page 5
new_page(story)
section_page(story, "Introduce the solution in one clean flow", "1:15 - 1:50")
story.append(script_box(
    '"Is problem ko address karne ke liye humne Orbital Sentinel banaya hai - ek simulated satellite observation aur ground-station platform."'
))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    "SIMULATOR  ->  NOISY OBSERVATIONS  ->  ONBOARD QUEUE  ->  COMMUNICATION LINK  ->  GROUND VALIDATION  ->  KALMAN TRACKING  ->  RISK EVIDENCE",
    "dark",
))
story.append(Paragraph("Say this slowly", styles["H2x"]))
story.append(script_box(
    '"Simulator virtual space objects create karta hai. Sensors noisy observations generate karte hain. Observations communication link se ground station tak aati hain. Ground station packets validate karta hai. Kalman filter better position aur uncertainty estimate karta hai. Finally, conjunction engine check karta hai ki debris satellite ke kitna close aur kab aayega."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Most important point: normal dashboard perfect simulator truth use nahi karta. Ye sirf wahi information show karta hai jo ground station ko actually receive hui hai."'
))
story.append(Spacer(1, 4 * mm))
story.append(callout(
    "If the judge remembers only one technical idea, make it truth separation: real simulated state, noisy sensor measurement and current ground knowledge are three different things.",
    "cyan",
))

# Page 6
new_page(story)
section_page(story, "Dashboard orientation", "1:50 - 2:15")
if SCREENSHOT.exists():
    img = Image(str(SCREENSHOT))
    img.drawWidth = 166 * mm
    img.drawHeight = 166 * mm * 877 / 1914
    story.append(img)
    story.append(Spacer(1, 3 * mm))
story.append(mini_table(
    ["AREA", "SIMPLE EXPLANATION"],
    [
        ["Left", "SAT-01 is the protected satellite. SHARD-09 is the important debris fragment."],
        ["Center", "The globe shows estimated ground tracks, not perfect hidden truth."],
        ["Communication", "Queue, data age, latency, delivered, dropped and duplicate observations."],
        ["Right", "Closest-approach evidence: TCA, miss distance, uncertainty and relative speed."],
        ["Bottom", "Communication phases, queue, uncertainty and real alert revisions."],
        ["Evidence drawer", "RMSE, size interval, communication metrics and incident exports."],
    ],
    [35 * mm, 131 * mm],
))
story.append(Spacer(1, 3 * mm))
story.append(action_box("Point to SAT-01 and SHARD-09 first. Do not explain every panel. The dashboard is evidence for your story, not the story itself."))

# Page 7
new_page(story)
section_page(story, "Live demo: normal tracking and noisy data", "2:15 - 2:55")
story.append(action_box("Make sure controls are unlocked. Click Reset, then Run Demo. Keep Cues On."))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Hamare standard scenario mein ten objects hain. SAT-01 protected satellite hai, SHARD-09 important debris fragment hai, aur baaki ordinary debris objects hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Abhi communication Normal hai. New observations ground station tak aa rahi hain aur tracker positions aur uncertainty update kar raha hai."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Real sensors perfect nahi hote. Isliye hum position, velocity, brightness aur range readings mein controlled noise add karte hain."'
))
story.append(Paragraph("Kalman filter in one sentence", styles["H2x"]))
story.append(script_box(
    '"Kalman filter ek intelligent calculator hai. Ye previous movement ki prediction aur new noisy sensor reading ko combine karke better estimate banata hai."'
))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    "Do not teach the Kalman equations unless the judge asks. First explain the purpose: prediction + noisy measurement = improved estimate with uncertainty.",
    "amber",
))

# Page 8
new_page(story)
section_page(story, "Live demo: the blackout challenge", "2:55 - 3:35")
story.append(action_box("When the dashboard enters Outage, point to Queue Depth and Data Age. Pause for two seconds before speaking."))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    '"Space mein danger rukta nahi hai - sirf hamari information ruk jaati hai."',
    "dark",
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Ab complete communication outage hai. Observations generate ho rahi hain, lekin ground station tak transmit nahi ho rahi. Ye onboard queue mein pending messages ki tarah collect ho rahi hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Queue ko WhatsApp ke pending messages ki tarah samajhiye. Internet band ho toh message pending rehta hai. Connection wapas aaye toh deliver hota hai."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Objects move karte rehte hain, lekin ground station ka latest data old hota jata hai. Tracker ko last accepted information se prediction karni padti hai."'
))
story.append(Paragraph("Involve the judge", styles["H2x"]))
story.append(script_box(
    '"Ab aap operator hain. Aapke paas old location hai, new observations nahi hain aur encounter closer aa raha hai. Kya aap is information par blindly decision lena chahenge?"'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Exactly. Isi liye Orbital Sentinel sirf location nahi dikhata. Ye data age aur uncertainty bhi dikhata hai."'
))

# Page 9
new_page(story)
section_page(story, "Live demo: recovery restores confidence", "3:35 - 4:00")
story.append(action_box("As Recovery begins, point to the queue draining and delivered count increasing."))
story.append(Spacer(1, 4 * mm))
story.append(script_box(
    '"Communication wapas aa gayi, lekin system pending packets ko blindly accept nahi karta."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Har packet validate hota hai. Duplicate aur invalid observations reject hoti hain. Late observations unke actual observation time aur sequence ke correct order mein process hoti hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Jaise-jaise evidence ground station tak pahunchta hai, tracker apni estimate aur uncertainty update karta hai. Risk assessment bhi new evidence ke basis par revise hota hai."'
))
story.append(Spacer(1, 5 * mm))
story.append(callout(
    '"Hum sirf connection recover nahi karte - hum decision ka confidence recover karte hain."',
    "cyan",
))
story.append(Paragraph("What is technically happening", styles["H2x"]))
story.append(bullets([
    "The queue releases packets at a controlled rate.",
    "Ground ingestion validates structure, identity and ordering.",
    "The tracker replays accepted late evidence in observation-time order.",
    "The conjunction event keeps a stable ID and records each revision.",
]))

# Page 10
new_page(story)
section_page(story, "Explain the risk without space jargon", "4:00 - 4:40")
story.append(action_box("Select the SAT-01 <-> SHARD-09 alert. Point to one number at a time."))
story.append(Spacer(1, 3 * mm))
story.append(mini_table(
    ["TERM", "WHAT YOU SAY"],
    [
        ["Relative speed", "Debris satellite ke comparison mein kitni speed se move kar raha hai."],
        ["TCA", "Dono objects sabse close kab honge."],
        ["Nominal miss", "Closest moment par estimated minimum distance."],
        ["Uncertainty", "System ko position estimate par kitna confidence hai."],
        ["Guarded miss", "Uncertainty consider karke safe-side conservative distance."],
        ["Risk band", "Distance, uncertainty and remaining time ka explainable summary."],
    ],
    [36 * mm, 130 * mm],
))
story.append(Spacer(1, 4 * mm))
story.append(script_box(
    '"System calculate karta hai ki debris satellite ke kitna close aur kab aayega. Saath hi system ye bhi report karta hai ki is estimate mein kitni uncertainty hai."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Available evidence ke basis par risk Low, Medium, High ya Critical ho sakta hai."'
))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    "CRITICAL does not mean collision confirmed. It is a demonstration risk band, not an operational collision probability.",
    "magenta",
))

# Page 11
new_page(story)
section_page(story, "Show measurable proof", "4:40 - 5:20")
story.append(action_box("Click Show measurement + truth. Then open Mission Evidence. Read the live values from the screen; do not memorize old numbers."))
story.append(Paragraph("1. Tracking error", styles["H2x"]))
story.append(script_box(
    '"RMSE simple language mein average tracking error hai. Smaller RMSE means better tracking. Raw RMSE direct noisy readings ki error hai. Filtered RMSE Kalman estimate ki error hai."'
))
story.append(Paragraph("2. Debris size interval", styles["H2x"]))
story.append(script_box(
    '"Delivered brightness aur measured distance se system debris ka approximate size interval estimate karta hai. Exact number ke bajay range dena scientifically more honest hai."'
))
story.append(Paragraph("3. Communication performance", styles["H2x"]))
story.append(script_box(
    '"System mean, p50 aur p95 communication delay report karta hai. Saath mein peak queue, drops, outage duration aur recovery duration bhi available hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(callout(
    '"This is not only an animation. The prototype reports measurable tracking, size and communication outcomes required by the problem statement."',
    "cyan",
))
story.append(Paragraph("How to speak the live values", styles["H2x"]))
story.append(body('Say: "Current run mein raw RMSE ___ km hai aur filtered RMSE ___ km hai. SHARD-09 ka estimated size ___ se ___ metre ke beech hai. Communication p95 delay ___ ms hai."'))

# Page 12
new_page(story)
section_page(story, "Why this solution is different", "5:20 - 5:45")
story.append(mini_table(
    ["ORDINARY VISUALIZER", "ORBITAL SENTINEL"],
    [
        ["Object yahan hai", "Object probably yahan hai, with uncertainty"],
        ["Perfect assumed data", "Ground-received noisy evidence"],
        ["Network always works", "Normal, degraded, outage and recovery"],
        ["Red warning", "TCA, miss, uncertainty and reasons"],
        ["Current screen only", "Revision history and incident evidence"],
    ],
    [75 * mm, 91 * mm],
))
story.append(Spacer(1, 5 * mm))
story.append(script_box(
    '"Orbital Sentinel ki innovation sirf 3D globe ya red alert nahi hai. Hum communication failure, tracking uncertainty aur risk assessment ko one end-to-end evidence pipeline mein connect karte hain."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Most visualizers perfect data dikhate hain. Hamara dashboard operator ka actual knowledge state show karta hai - jo ground station currently jaanta hai, na ki simulator ka hidden perfect truth."'
))
story.append(Spacer(1, 4 * mm))
story.append(callout(
    '"Every alert has a reason. Every reason has evidence. Every piece of evidence has a timestamp."',
    "dark",
))

# Page 13
new_page(story)
section_page(story, "Be honest about limitations", "5:45 - 6:00")
story.append(script_box(
    '"Ye controlled synthetic simulation hai, flight-certified operational system nahi. Hum live satellite launch ya autonomous maneuver execution provide nahi karte."'
))
story.append(Spacer(1, 3 * mm))
story.append(script_box(
    '"Risk labels operational collision probability nahi hain. Size estimate reflectivity assumptions par depend karta hai. Evaluation mode testing ke liye simulator truth compare karta hai aur normal operation se separate hai."'
))
story.append(Paragraph("Why saying this helps", styles["H2x"]))
story.append(bullets([
    "It shows scientific responsibility.",
    "It prevents exaggerated claims that judges can challenge.",
    "It gives a clear future roadmap: authorised data feeds, persistence and multi-station tracking.",
]))
story.append(Spacer(1, 4 * mm))
story.append(callout(
    "Never say: 100% accurate, collision confirmed, real NASA system, operational collision probability, or automatic satellite maneuver.",
    "amber",
))

# Page 14
new_page(story)
section_page(story, "Memorable final close", "6:00 - 6:20")
story.append(script_box(
    '"Space mein hum debris ko move karne se stop nahi kar sakte. Perfect sensors guarantee nahi kar sakte. Uninterrupted communication bhi guarantee nahi kar sakte."'
))
story.append(Spacer(1, 4 * mm))
story.append(script_box(
    '"Lekin hum uncertainty ko visible bana sakte hain, har alert ko explainable bana sakte hain aur har decision ko evidence-backed bana sakte hain."'
))
story.append(Spacer(1, 8 * mm))
story.append(callout(
    '"Orbital Sentinel ye pretend nahi karta ki system sab kuch perfectly jaanta hai. Ye clearly batata hai ki hum kya jaante hain, kitne confidence se jaante hain, aur kab us information par trust karna risky ho jata hai."',
    "dark",
))
story.append(Spacer(1, 8 * mm))
story.append(Paragraph(
    '"Orbital Sentinel turns noisy and interrupted observations into transparent, uncertainty-aware and evidence-backed orbital risk awareness."',
    styles["QuoteBig"],
))
story.append(Spacer(1, 8 * mm))
story.append(script_box('"Thank you. We are ready for your questions."'))

# Page 15
new_page(story)
section_page(story, "Judge questions - short confident answers", "Q&A")
qa_rows = [
    ["Is this real satellite data?", "Current prototype deterministic synthetic data use karta hai so failures safely reproduce ho sakein. Architecture authorised observation feeds ke saath integrate ho sakti hai."],
    ["Where is the intelligence?", "Kalman state estimation noisy measurements ko combine karta hai; conjunction analysis uncertainty ke saath future close approach assess karta hai."],
    ["Why Kalman filter?", "Sensor readings noisy hoti hain. Filter prediction aur measurement combine karke improved estimate aur uncertainty provide karta hai."],
    ["Does Critical mean collision?", "Nahi. Critical demonstration risk band hai, collision confirmation ya operational probability nahi."],
    ["What happens in outage?", "New observations onboard queue mein collect hoti hain. Ground track last accepted evidence se predict karta hai and becomes stale."],
    ["What happens in recovery?", "Packets controlled rate par deliver, validate, deduplicate and correct observation-time order mein replay hote hain."],
    ["How do you prove improvement?", "Raw measurement RMSE ko filtered RMSE se compare karte hain, plus size interval and communication delay report karte hain."],
    ["Can it move the satellite?", "Nahi. Current scope tracking, uncertainty and evidence-backed alerts hai; maneuver execution intentionally excluded hai."],
    ["What is unique?", "Communication failure ko tracking uncertainty and explainable conjunction risk ke saath end-to-end connect karna."],
]
story.append(mini_table(["QUESTION", "ANSWER"], qa_rows, [52 * mm, 114 * mm]))

# Page 16
new_page(story)
section_page(story, "Space-tech words in plain language", "Glossary")
story.append(mini_table(
    ["TERM", "SIMPLE MEANING"],
    [
        ["Space debris", "Space mein broken satellite ya rocket ka uncontrolled piece."],
        ["Observation", "Sensor se received information."],
        ["Noise", "Measurement ki small error."],
        ["Ground station", "Earth par control and processing system."],
        ["Queue", "Pending messages waiting for delivery."],
        ["Kalman filter", "Prediction and noisy reading combine karne wala estimator."],
        ["Uncertainty", "Estimate par kitna confidence hai."],
        ["Conjunction", "Do space objects ka predicted close approach."],
        ["TCA", "Objects sabse close kab honge."],
        ["Miss distance", "Closest moment par estimated separation."],
        ["Relative speed", "Ek object doosre ke comparison mein kitni speed se move karta hai."],
        ["RMSE", "Average tracking error; lower is better."],
        ["p95 delay", "95 percent observations is delay ke andar delivered hui."],
        ["Guarded miss", "Uncertainty consider karke conservative miss distance."],
    ],
    [48 * mm, 118 * mm],
))

# Page 17
new_page(story)
section_page(story, "One-page cue card", "Memorise this flow")
story.append(callout("PROBLEM  ->  OBJECTS  ->  NOISE  ->  OUTAGE  ->  RECOVERY  ->  RISK  ->  EVIDENCE", "dark"))
story.append(Spacer(1, 4 * mm))
cue_rows = [
    ["VIDEO", '"Impact sudden nahi tha. Warning signs pehle se available the."'],
    ["PROBLEM", '"Objects move karte rehte hain; ground information noisy ya missing ho sakti hai."'],
    ["SOLUTION", '"Validate evidence, estimate state and uncertainty, assess close approach."'],
    ["NORMAL", '"Fresh observations arrive; tracker updates position and confidence."'],
    ["OUTAGE", '"Space mein danger rukta nahi - sirf hamari information ruk jaati hai."'],
    ["RECOVERY", '"Connection ke saath decision confidence bhi recover hota hai."'],
    ["RISK", '"TCA, miss distance, uncertainty and lead time explain the band."'],
    ["PROOF", '"Raw vs filtered RMSE, size interval and communication delay."'],
    ["CLOSE", '"What we know, how well we know it, and when not to trust it."'],
]
story.append(mini_table(["BEAT", "ONE LINE"], cue_rows, [30 * mm, 136 * mm]))
story.append(Spacer(1, 5 * mm))
story.append(Paragraph("Three lines worth memorising exactly", styles["H2x"]))
story.append(callout('1. "Space mein danger rukta nahi hai - sirf hamari information ruk jaati hai."', "cyan"))
story.append(Spacer(1, 2 * mm))
story.append(callout('2. "Hum sirf connection recover nahi karte - hum decision ka confidence recover karte hain."', "cyan"))
story.append(Spacer(1, 2 * mm))
story.append(callout('3. "Every alert has a reason, every reason has evidence, and every evidence has a timestamp."', "cyan"))

# Page 18
new_page(story)
section_page(story, "Rehearsal and failure-recovery checklist", "Before judges arrive")
story.append(Paragraph("Before the pitch", styles["H2x"]))
story.append(bullets([
    "Open http://localhost:3000 and use full-screen mode.",
    "Unlock controls, confirm evaluation is available, then Reset.",
    "Keep Cues On, Mission Evidence closed and SAT-01 visible.",
    "Test video playback and keep a local backup copy.",
    "Rehearse with a timer: target 6 minutes before Q&A.",
    "Read live measurements from the screen; never invent a number.",
]))
story.append(Paragraph("If something goes wrong", styles["H2x"]))
story.append(mini_table(
    ["PROBLEM", "RECOVERY LINE / ACTION"],
    [
        ["Demo is in a strange state", "Click Reset, then Run Demo. The seeded scenario is reproducible."],
        ["Evaluation values are equal", "After Reset only one sample exists. Let several observations arrive."],
        ["No alert yet", "Explain that both tracks need enough accepted observations before screening begins."],
        ["Localhost fails", "Use the recorded backup demo and continue the same narration."],
        ["You forget a line", "Return to: Problem -> Outage -> Recovery -> Risk -> Evidence."],
        ["Judge interrupts", "Answer briefly, then say: I will show that exact evidence in the next step."],
    ],
    [52 * mm, 114 * mm],
))
story.append(Spacer(1, 6 * mm))
story.append(callout(
    "Final mindset: you are not trying to sound like an aerospace scientist. You are helping the judge understand one decision problem clearly, then proving that your working prototype handles it responsibly.",
    "dark",
))


doc.build(story, onFirstPage=page_header_footer, onLaterPages=page_header_footer)
print(OUTPUT)
