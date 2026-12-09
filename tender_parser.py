from bs4 import BeautifulSoup


def extract_status(html, number):
    soup = BeautifulSoup(html, "html.parser")
    matches = []
    for table in soup.find_all("table"):
        columns = {}
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"], recursive=False)
            labels = [cell.get_text(" ", strip=True) for cell in cells]
            if "Номер закупки" in labels and "Статус" in labels:
                columns = {label: labels.index(label) for label in ("Номер закупки", "Статус")}
                continue
            if not columns or len(cells) <= max(columns.values()):
                continue
            if number in labels[columns["Номер закупки"]].split():
                matches.append(labels[columns["Статус"]])
    if len(matches) != 1 or not matches[0]:
        raise ValueError("Не удалось однозначно определить статус по точному номеру закупки")
    return matches[0]
