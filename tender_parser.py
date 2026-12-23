from bs4 import BeautifulSoup


def clean(cell):
    return " ".join(cell.get_text(" ", strip=True).split())


def extract_tender(html, number):
    matches = []
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.find_all("table")
    if not tables:
        raise ValueError("В ответе нет таблицы закупок. Возможно, получена служебная страница.")
    found_header = False
    for table in tables:
        columns = {}
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"], recursive=False)
            labels = [clean(cell) for cell in cells]
            headers = [label.rstrip(" ↑↓▲▼") for label in labels]
            if "Номер закупки" in headers and "Статус" in headers:
                found_header = True
                columns = {label: i for i, label in enumerate(headers)}
                continue
            if not columns or len(cells) <= columns["Номер закупки"]:
                continue
            parts = labels[columns["Номер закупки"]].split(maxsplit=1)
            if not parts or parts[0] != number:
                continue
            if columns["Статус"] >= len(labels):
                raise ValueError("В строке закупки отсутствует ячейка статуса.")
            details = {"external": parts[1] if len(parts) > 1 else ""}
            for label, i in columns.items():
                if i >= len(cells):
                    continue
                if label.startswith("Организация"):
                    link = cells[i].find("a", href=True)
                    details["subject"] = clean(link) if link else ""
                    details["customer"] = labels[i].removesuffix(details["subject"]).strip()
                elif label.startswith("Вид процедуры"):
                    details["procedure"] = labels[i]
                elif label.startswith("Предложения"):
                    details["deadline"] = labels[i]
                elif "стоимость" in label.lower():
                    details["price"] = labels[i] if labels[i] not in ("-", "—") else ""
            matches.append((labels[columns["Статус"]], details))
    if not found_header:
        raise ValueError("В таблицах нет заголовков «Номер закупки» и «Статус» в одной строке.")
    if not matches:
        raise ValueError("В таблице не найдено точное совпадение номера закупки.")
    if len(matches) > 1:
        raise ValueError(f"Найдено несколько строк с одним номером ({len(matches)}). Статус неоднозначен.")
    if matches[0][0] in ("", "-", "—"):
        raise ValueError("Строка найдена, но статус закупки не заполнен.")
    return matches[0]


def extract_status(html, number):
    return extract_tender(html, number)[0]
