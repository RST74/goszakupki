from bs4 import BeautifulSoup


def clean(cell):
    return " ".join(cell.get_text(" ", strip=True).split())


def extract_tender(html, number):
    matches = []
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        columns = {}
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"], recursive=False)
            labels = [clean(cell) for cell in cells]
            if "Номер закупки" in labels and "Статус" in labels:
                columns = {label: i for i, label in enumerate(labels)}
                continue
            if not columns or len(cells) <= max(columns["Номер закупки"], columns["Статус"]):
                continue
            parts = labels[columns["Номер закупки"]].split(maxsplit=1)
            if not parts or parts[0] != number:
                continue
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
    if len(matches) != 1 or not matches[0][0]:
        raise ValueError("Не удалось однозначно определить статус по точному номеру закупки")
    return matches[0]


def extract_status(html, number):
    return extract_tender(html, number)[0]
