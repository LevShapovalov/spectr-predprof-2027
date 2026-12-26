"""Сборка отчёта из исходных результатов benchmark.py и схем проекта."""

import argparse
import json
import os
from math import ceil
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape, quoteattr

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

ROOT = Path(__file__).resolve().parent
FONT_DIR = Path(os.environ.get("FESTIVAL_REPORT_FONTS", "/System/Library/Fonts/Supplemental"))
REGULAR = FONT_DIR / "Arial.ttf"
BOLD = FONT_DIR / "Arial Bold.ttf"
if not REGULAR.is_file():
    REGULAR = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    BOLD = REGULAR.with_name("DejaVuSans-Bold.ttf")
pdfmetrics.registerFont(TTFont("Body", str(REGULAR)))
pdfmetrics.registerFont(TTFont("Bold", str(BOLD)))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Bold")

INK = colors.HexColor("#0b1b30")
PINE = colors.HexColor("#066260")
MUTE = colors.HexColor("#405871")
LINE = colors.HexColor("#c6d6df")
PANEL = colors.HexColor("#eff6fa")
LIME = colors.HexColor("#87ecdc")
ORANGE = colors.HexColor("#a45a2e")
WIDTH = 491
STYLES = {
    "h1": ParagraphStyle("h1", fontName="Bold", fontSize=39, leading=43, textColor=INK),
    "h": ParagraphStyle("h", fontName="Bold", fontSize=23, leading=28, textColor=INK,
                        spaceAfter=12),
    "sub": ParagraphStyle("sub", fontName="Bold", fontSize=13, leading=16, textColor=PINE,
                          spaceBefore=10, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="Body", fontSize=10.5, leading=15,
                           textColor=INK, spaceAfter=8),
    "small": ParagraphStyle("small", fontName="Body", fontSize=9, leading=13,
                            textColor=MUTE, spaceAfter=6),
    "meta": ParagraphStyle("meta", fontName="Bold", fontSize=10, leading=14,
                           textColor=PINE, spaceAfter=10),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=8.6, leading=11, textColor=INK),
    "center": ParagraphStyle("center", fontName="Body", fontSize=9, leading=12,
                             textColor=INK, alignment=TA_CENTER),
}


def p(text, style="body"):
    return Paragraph(text, STYLES[style])


def label(drawing, x, y, value, size=10, color=INK, align="middle", bold=False):
    drawing.add(String(x, y, value, fontName="Bold" if bold else "Body",
                       fontSize=size, fillColor=color, textAnchor=align))


def box(drawing, x, y, width, height, *lines, fill=PANEL):
    drawing.add(Rect(x, y, width, height, rx=5, ry=5, fillColor=fill, strokeColor=LINE))
    for index, item in enumerate(lines):
        label(drawing, x+width/2, y+height/2+(len(lines)-1)*6-index*12-3, item,
              size=8.1, bold=index == 0)


def arrow(drawing, x, y, end_x, end_y, color=PINE):
    drawing.add(Line(x, y, end_x, end_y, strokeColor=color, strokeWidth=1))
    dx, dy = end_x - x, end_y - y
    norm = (dx*dx + dy*dy)**.5
    if norm:
        ux, uy = dx/norm, dy/norm
        drawing.add(Polygon([end_x,end_y,end_x-6*ux+3*uy,end_y-6*uy-3*ux,
                             end_x-6*ux-3*uy,end_y-6*uy+3*ux],
                            fillColor=color, strokeColor=None))


def booking_bpmn():
    d = Drawing(WIDTH, 212)
    d.add(Rect(0, 1, WIDTH, 201, strokeColor=LINE, fillColor=None))
    d.add(Line(0, 116, WIDTH, 116, strokeColor=LINE))
    label(d, 10, 188, "Посетитель", size=9, align="start", bold=True)
    label(d, 10, 101, "Система", size=9, align="start", bold=True)
    d.add(Circle(27, 151, 9, strokeColor=PINE, fillColor=None))
    box(d, 49, 133, 107, 36, "Отправить запрос", "на запись")
    box(d, 113, 49, 100, 36, "Проверить роль,", "места и пересечения")
    d.add(Polygon([269,67,240,86,215,67,240,48], strokeColor=PINE, fillColor=PANEL))
    label(d, 240, 64, "×", size=12, bold=True)
    box(d, 305, 76, 107, 30, "Сохранить бронь", fill=LIME)
    box(d, 305, 18, 107, 30, "Вернуть причину отказа")
    box(d, 310, 133, 119, 36, "Увидеть результат", "записи")
    d.add(Circle(457,151,9,strokeColor=PINE,fillColor=None,strokeWidth=2))
    arrow(d,36,151,49,151)
    arrow(d,132,133,132,85)
    arrow(d,213,67,215,67)
    arrow(d,255,76,305,91)
    arrow(d,255,57,305,33)
    arrow(d,357,106,357,133)
    d.add(Line(412,33,443,33,strokeColor=PINE))
    d.add(Line(443,33,443,118,strokeColor=PINE))
    d.add(Line(443,118,400,118,strokeColor=PINE))
    arrow(d,400,118,400,133)
    arrow(d,429,151,448,151)
    label(d, 277, 91, "да", size=8)
    label(d, 277, 40, "нет", size=8)
    return d

def components():
    d = Drawing(WIDTH, 128)
    box(d, 1, 40, 103, 43, "«client» Браузер", "HTML · CSS · JS")
    box(d, 151, 40, 130, 43, "«component» Flask", "app.py · Jinja")
    box(d, 341, 81, 148, 38, "«component» Планировщик", "scheduler.py · conflicts.py")
    box(d, 341, 8, 148, 38, "«database» SQLite", "schema.sql")
    arrow(d, 104, 61, 151, 61)
    arrow(d, 281, 67, 340, 99)
    arrow(d, 281, 54, 340, 26)
    label(d, 127, 69, "HTTP", size=8)
    label(d, 310, 52, "SQL", size=8)
    return d


def er():
    d = Drawing(WIDTH, 249)
    # 1:0..n edges are directed from the parent table to the referencing table.
    box(d, 4, 174, 132, 51, "rooms", "PK id · name · capacity", "lab · opens · closes")
    box(d, 4, 98, 132, 51, "kits", "PK id · name", "opens · closes")
    box(d, 4, 22, 132, 51, "protocols", "PK id · name", "checklist · approved")
    box(d, 188, 92, 138, 96, "events", "PK id · title · description", "day · duration · seats · kind",
        "FK protocol_id · FK kit_id", "FK room_id · start · status")
    box(d, 363, 112, 125, 55, "bookings", "PK/FK event_id", "PK/FK user_id")
    box(d, 363, 194, 125, 50, "users", "PK id · email · name", "password_hash · role")
    for x1, y1, x2, y2 in [(136,200,188,170),(136,124,188,124),(136,48,188,111),
                            (326,138,363,138),(425,194,425,167)]:
        arrow(d,x1,y1,x2,y2)
    label(d, 162, 205, "0..1 → 0..N", size=7)
    label(d, 162, 133, "0..1 → 0..N", size=7)
    label(d, 161, 107, "0..1 → 0..N", size=7)
    label(d, 345, 148, "1 → 0..N", size=7)
    label(d, 449, 179, "1 → 0..N", size=7)
    return d


def flow():
    d = Drawing(WIDTH, 222)
    box(d, 1, 159, 143, 49, "Вход", "Черновики, площадки,", "комплекты и занятость")
    box(d, 175, 159, 143, 49, "Кандидаты слотов", "Сетка 15 минут и все", "статические ограничения")
    box(d, 347, 159, 143, 49, "Два прохода", "Проверка пересечений", "по залам и комплектам")
    box(d, 347, 83, 143, 49, "Выбрать и доработать", "Добавить черновики,", "затем сократить резерв")
    d.add(Polygon([301,106,246,136,191,106,246,76], strokeColor=PINE, fillColor=PANEL))
    label(d,246,109,"Все события",size=8,bold=True)
    label(d,246,98,"размещены?",size=8)
    box(d, 1, 84, 143, 45, "Полный результат", "Сохранить слоты")
    box(d, 172, 3, 149, 47, "Частичный результат", "Сохранить допустимое,", "показать список и причины")
    arrow(d,144,183,175,183)
    arrow(d,318,183,347,183)
    arrow(d,419,159,419,132)
    arrow(d,347,106,301,106)
    arrow(d,191,106,144,106)
    arrow(d,246,76,246,50)
    label(d,166,115,"да",size=8)
    label(d,261,61,"нет",size=8)
    return d


def graph(data, key, title, maximum, ticks):
    d = Drawing(239, 186)
    left, bottom, height = 38, 34, 112
    x_positions = (64, 128, 192)
    label(d, 8, 167, title, 10, align="start", bold=True)
    for value in ticks:
        y = bottom + value/maximum*height
        label(d,left-6,y-3,str(value),7,align="end",color=MUTE)
        d.add(Line(left,y,225,y,strokeColor=LINE,strokeWidth=.5))
    for index, x in enumerate(x_positions):
        label(d,x,bottom-12,str(data[index*2]["events"]),8,color=MUTE)
        for offset, color, row in [(-10,MUTE,data[index*2]), (10,PINE,data[index*2+1])]:
            bar = row[key]/maximum*height
            d.add(Rect(x+offset-7,bottom,14,bar,fillColor=color,strokeColor=None))
    label(d, 133, 5, "Число мероприятий", 8, color=MUTE)
    return d


def grid(rows, widths):
    values = [[value if isinstance(value, Paragraph) else p(escape(str(value)), "cell")
               for value in row] for row in rows]
    t = Table(values, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),LIME), ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,PANEL]),
        ("VALIGN",(0,0),(-1,-1),"TOP"), ("LINEBELOW",(0,0),(-1,-1),.35,LINE),
        ("TOPPADDING",(0,0),(-1,-1),6), ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    return t


def footer(canvas, doc):
    canvas.setStrokeColor(LINE)
    canvas.line(52, 44, A4[0]-52, 44)
    canvas.setFont("Body", 8)
    canvas.setFillColor(MUTE)
    canvas.drawString(52, 30, "СПЕКТР    /    ПРЕДПРОФ 2026/27")
    canvas.drawRightString(A4[0]-52,30,str(doc.page))


def cover_rows(details):
    fields = (
        ("team", "Название команды"),
        ("members", "ФИО участников и классы"),
        ("school", "Школа"),
        ("mentor", "ФИО руководителя"),
        ("repository", "Репозиторий"),
        ("video", "Авторское видео"),
    )
    rows = [["Титульный лист", "Сведения о команде"]]
    for key, label_text in fields:
        value = details.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"Поле {key} должно быть строкой.")
        value = value.strip()
        if key in {"repository", "video"} and value:
            address = urlparse(value)
            if address.scheme != "https" or not address.hostname:
                raise ValueError(f"В поле {key} нужна ссылка HTTPS.")
            value = p(f"<link href={quoteattr(value)} color='#066260'>"
                      f"{escape(value)}</link>", "cell")
        rows.append([label_text, value or "______________________________________"])
    return rows


def main():
    cli = argparse.ArgumentParser(description="Сборка технического отчёта «Спектра»")
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--team-json", type=Path, help="JSON со сведениями для титульного листа")
    source.add_argument("--interactive", action="store_true", help="Заполнить титульный лист в терминале")
    cli.add_argument("--output", type=Path, help="выходной файл PDF")
    args = cli.parse_args()
    details = {"repository": 'https://github.com/LevShapovalov/spectr-predprof-2027'}
    if args.team_json or args.interactive:
        if args.output is None or args.output.resolve() == (ROOT / "technical-report.pdf").resolve():
            cli.error("Укажите отдельный выходной файл через --output.")
        try:
            if args.interactive:
                supplied = {}
                for field, label in (("team", "Название команды"), ("members", "ФИО и классы участников"),
                                     ("school", "Школа"), ("mentor", "ФИО руководителя"),
                                     ("video", "Ссылка на авторское видео (можно добавить позже)")):
                    supplied[field] = input(f"{label} > ").strip()
            else:
                supplied = json.loads(args.team_json.read_text(encoding="utf-8"))
            if not isinstance(supplied, dict):
                raise ValueError("Сведения о команде должны быть объектом JSON.")
            details.update((key, value) for key, value in supplied.items() if value)
            cover = cover_rows(details)
        except (OSError, ValueError) as error:
            cli.error(str(error))
    else:
        cover = cover_rows(details)

    datasets = json.loads((ROOT / "benchmark.json").read_text())
    improved = datasets["measurements"]
    regular = [row for row in improved if row["dataset"] == "обычный"]
    time_step = max(1, ceil(max(row["ms"] for row in regular) / 4))
    report = SimpleDocTemplate(str(args.output or ROOT / "technical-report.pdf"), pagesize=A4, leftMargin=52,
                               rightMargin=52, topMargin=50, bottomMargin=58,
                               title="Спектр — технический отчёт", author="Проект Спектр")
    hero = Image(str(ROOT.parent / "static/luna.webp"), width=491, height=164)
    pages = [
        p("МОСКОВСКАЯ ПРЕДПРОФЕССИОНАЛЬНАЯ ОЛИМПИАДА", "meta"), Spacer(1,21), hero,
        Spacer(1,30), p("Спектр", "h1"), Spacer(1,12),
        p("Система управления фестивалем", "h"),
        p("Практика «Информационные технологии» · Командный кейс № 1 · 2026/27"),
        Spacer(1,29),
        grid(cover, [200,291]),
        PageBreak(),
        p("Роли и бизнес-процесс","h"),
        p("<b>Организатор</b> редактирует справочники и программу, формирует расписание, "
          "сравнивает базовый и улучшенный планы до публикации, переносит и отменяет события."),
        p("<b>Посетитель</b> создаёт аккаунт, выбирает событие и управляет своими записями. "
          "Гостю доступна опубликованная программа."),
        p("Научный практикум", "sub"),
        p("Организатор готовит чек-лист практикума и утверждает протокол. Для публикации "
          "практикума одновременно нужны утверждённый протокол, лаборатория подходящей "
          "вместимости и свободный комплект. При отзыве уже используемого протокола приложение "
          "отклоняет изменение до снятия зависимых мероприятий с расписания."),
        p("BPMN · запись посетителя", "sub"), booking_bpmn(),
        p("Соответствие коду. Маршрут booking в app.py проверяет права, статус события, "
          "дубликат, лимит мест и пересечение с другими записями. Таблица bookings фиксирует "
          "результат транзакции. Интерфейс отображает подтверждение или причину отказа.", "small"),
        p("Перенос и отмена", "sub"),
        p("При переносе система проверяет площадку, комплект и пересечения у записанных "
          "посетителей. Бронь хранит идентификатор события и сразу показывает новое время. "
          "При записи из старой вкладки сервер сверяет время, зал и длительность. После переноса требуется новое подтверждение. Отмена очищает слоты и удаляет брони в одной транзакции."),
        PageBreak(),
        p("Архитектура и данные","h"),
        p("Python и Flask дают серверную маршрутизацию, шаблоны и проверку прав в одном "
          "процессе. Jinja формирует HTML, а JavaScript обновляет список при смене фильтров. SQLite хранит проект "
          "одним файлом, обеспечивает связи и транзакции. Waitress запускает WSGI-приложение."),
        p("UML · компоненты","sub"), components(),
        p("ER · сущности и кратности","sub"), er(),
        p("Опубликованный слот хранится в events. room_id, kit_id и protocol_id допускают "
          "NULL согласно статусу и формату. В bookings оба внешних ключа образуют составной "
          "первичный ключ. Изменения выполняются в BEGIN IMMEDIATE, поэтому два запроса "
          "не занимают последнее место одновременно. Пароли хранятся как scrypt-хеши "
          "Werkzeug. Формы проверяют CSRF-токен.", "small"),
        PageBreak(),
        p("Алгоритм расписания","h"), flow(),
        p("Вход и допустимость","sub"),
        p("Входом служат черновики, открытые интервалы площадок и комплектов, вместимости, "
          "протоколы и уже закреплённые слоты. Для дня мероприятия проверяются начала "
          "кратно 15 минутам в окне 09:00–18:00 МСК. Слоты считаются полуоткрытыми."),
        p("Два варианта на одном наборе","sub"),
        p("Базовый алгоритм рассматривает события по идентификатору и берёт ближайший "
          "допустимый слот. Улучшенный сначала рассматривает события с меньшим числом вариантов "
          "и отдаст приоритет залу с минимальным резервом мест. Затем сравниваются оба "
          "результата по паре (−число размещённых, сумма резервов)."),
        p("Локальная доработка","sub"),
        p("Для неразмещённого черновика алгоритм ищет окно. Если мешает одно "
          "событие из черновиков, он проверяет, можно ли перенести его. После этого "
          "подбирает площадки с меньшим резервом и заполняет оставшиеся свободные окна. "
          "Для каждого черновика ограничено число проверок переноса. Опубликованные "
          "слоты остаются закреплёнными."),
        p("Критерий качества и остановка","sub"),
        p("Резерв = Σ (вместимость площадки − лимит события) по размещённым событиям. "
          "При равной полноте меньший резерв означает более точный подбор площадок. Оба "
          "прохода завершаются при исчерпании конечных списков. Существующие слоты сохраняются. "
          "Задача решается эвристикой, которая не гарантирует глобальный оптимум."),
        p("Оба прохода переиспользуют сетку для одинаковой даты и длительности. "
          "Occupancy группирует занятые слоты по дню и площадке или комплекту, затем "
          "conflicts.pair_conflicts проверяет пересечения. scheduler.build выбирает "
          "вариант, маршрут plan сохраняет допустимые размещения.", "small"),
        PageBreak(),
        p("Измерения эффективности","h"),
        p(escape(datasets["environment"]) + ". 1 прогрев, 7 замеров каждого режима, "
          "медиана времени. Только алгоритм, без HTTP и СУБД. Обычный набор использует "
          "6 площадок и 3 комплекта, дефицитный — 1 площадку и 1 комплект."),
        p("Серый — базовый проход, зелёный — улучшенный. Оба проходят одни ограничения.", "small"),
        Table([[graph(regular,"ms","Время алгоритма, мс",4*time_step,range(0,5*time_step,time_step)),
                graph(regular,"seat_waste","Резерв мест",2250,[0,750,1500,2250])]],
              colWidths=[245,245], hAlign="LEFT"),
    ]
    table = [["Набор","Событий","Режим","Медиана, мс","Размещено","Резерв","Δ к базе"]]
    base = {}
    for row in improved:
        key = row["dataset"],row["events"]
        if row["mode"] == "base":
            base[key] = row["seat_waste"]
        table.append([key[0], key[1], "базовый" if row["mode"]=="base" else "улучш.",
                      f'{row["ms"]:.2f}', f'{row["placed"]}/{key[1]} · {row["completeness"]:.0f}%',
                      row["seat_waste"], "—" if row["mode"]=="base" else
                      f'{row["seat_waste"]-base[key]:+d}'])
    pages += [
        grid(table,[68,52,62,78,92,60,79]), Spacer(1,10),
        p("Нарушения в каждом прогоне по каждому виду равны 0. Проверены вместимость, "
          "оборудование, допуск по протоколу, интервалы зала и комплекта, границы дня и "
          "пересечения по залу и комплекту. В дефицитном наборе ресурс доступен 60 минут, "
          "поэтому из четырёх 45-минутных событий возможно разместить только одно.", "small"),
        p("На обычном наборе полнота сохранена. Улучшенный вариант уменьшил резерв мест "
          "на всех трёх размерах задачи. Цена уменьшения — дополнительное время второго "
          "прохода. Исходные замеры и запуски описаны в benchmark.csv и README.", "small"),
        p("На двух отдельных наборах из трёх событий локальная доработка подняла "
          "полноту с 2 до 3 событий и сократила резерв с 60 до 40 при полной программе. "
          "Оба примера есть в тесте test_refinement_adds_event_and_reduces_room_waste.", "small"),
        PageBreak(),
        p("Проверка реализации","h"),
        grid([["Сценарий","Ожидание","Результат проверки"],
              ["Роль посетителя и CSRF","Доступ к панели запрещён, запрос без токена отклонён","403 для панели, 400 без токена"],
              ["Запись и повторный вход","Первая запись сохранена, повторная отклонена","Запись видна в «Моих записях»"],
              ["Вместимость и пересечение","Повторный посетитель не займёт полное событие","Сервер возвращает причину отказа"],
              ["Два запроса на последнее место","Успешен только один запрос","В базе ровно одна бронь"],
              ["Недопустимый перенос","Слот не изменился","Площадка занята, запись сохранена"],
              ["Допустимый перенос и отмена","Время обновилось, при отмене бронь удалена","13:00 в кабинете, затем записей нет"],
              ["Изменение справочников","Связанный слот защищён","Изменения вместимости и окна комплекта отклонены"],
              ["Неутверждённый протокол","Черновик остаётся вне программы","После утверждения появился слот"],
              ["Старт на границе интервала","Касание границ допустимо","Конфликт отсутствует"]], [135,180,176]),
        p("Воспроизведение", "sub"),
        p("Выполните python -m unittest discover -s tests -v и python benchmark.py из "
          "окружения с установленными зависимостями. На странице программы проверьте "
          "отбор по дате, площадке, формату и свободным местам. Подробная последовательность для записи ролика "
          "находится в docs/defense.md."),
        p("OpenCode при установке","sub"),
        p("install.sh готовит отдельную рабочую копию и запускает CLI бесплатной модели. "
          "Контракт охватывает демоданные, конфликты и список неразмещённых событий, "
          "а также страницу расписания. Установщик извлекает четыре файла из ответа модели и переносит из временного "
          "каталога после тестов. При неполном ответе или сбое тестов предусмотрен "
          "один повтор. Отдельные сценарии проверяют восстановление и остановку после отказа."),
        p("Версию 066093e проверили в контейнере Debian 13.7 ARM64 с лимитами 2 ядра и 4 ГБ. "
          "OpenCode 1.19.6 и DeepSeek V4.1 Flash Free сгенерировали четыре файла. "
          "Все 12 тестов прошли дважды. Приложение запустилось и ответило на HTTP-запрос "
          "с фильтром расписания. В версии 8649aba прошли 12 тестов подготовки. Генерацию остановил лимит OpenCode. Оба прогона описаны в docs/installation-check.txt.", "small"),
        p("Источник","sub"),
        p('<link href="https://cloud.predprof.olimpiada.ru/index.php/s/ZdnYi8WKtQ4TDiD" '
          'color="#066260">Задание кейса № 1 «Система управления фестивалем»</link>',"small"),
    ]
    report.build(pages, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    main()
