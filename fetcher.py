from urllib.parse import urlencode

from urllib.request import urlopen


def fetch_results(number):
    fields = ("num iceGiasNum text unp customer_text unpParticipant participant_text "
              "price_from price_to created_from created_to request_end_from request_end_to "
              "auction_date_from auction_date_to industry type status region appeal funds").split()
    params = {f"TendersSearch[{key}]": "" for key in fields}
    params["TendersSearch[num]"] = number
    url = "https://goszakupki.by/tenders/posted?" + urlencode(params)
    with urlopen(url, timeout=30) as response:
        return response.read()
