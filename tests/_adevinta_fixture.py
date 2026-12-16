"""Shared fixture for the Marktplaats / 2dehands tests.

The listing shape (keys, priceInfo, location, pictures, imageUrls, vipUrl, sellerInformation)
is copied from a recorded 2dehands /lrp/api/search response (jasp-nerd/marktplaats-mcp test
fixtures). The car values are those shown on 2dehands.be/l/auto-s/lotus/ for ad m2468214351.
"""


def listing(host="2dehands", item="m2468214351", title="Lotus Elise 1.8i 16v", cents=2099000,
            model="Elise", city="Aalst", cc="BE"):
    img = f"images.{host}.com/api/v1/hz-twh-pro-listing/images/8b389c23-ea29-4eac-81a5-d5b88a1b1e6c?rule=ecg_mp_eps"
    return {
        "itemId": item, "title": title, "description": "", "categorySpecificDescription": "",
        "priceInfo": {"priceCents": cents, "priceType": "FIXED"},
        "location": {"cityName": city, "countryName": "België", "countryAbbreviation": cc,
                     "distanceMeters": -1000, "latitude": 50.94, "longitude": 4.04},
        "date": "Vandaag",
        "imageUrls": [f"//{img}$_82.jpg"],
        "sellerInformation": {"sellerId": 60100233, "sellerName": "Autohandel Aalst", "isVerified": False},
        "categoryId": 127, "priorityProduct": "NONE",
        "attributes": [{"key": "constructionYear", "value": "2001", "values": ["2001"]},
                       {"key": "mileage", "value": "74.500 km", "values": ["74.500 km"]},
                       {"key": "fuel", "value": "Benzine", "values": ["Benzine"]},
                       {"key": "transmission", "value": "Handgeschakeld", "values": ["Handgeschakeld"]}],
        "extendedAttributes": [{"key": "model", "value": model, "values": [model]}],
        "pictures": [{"id": 0, "mediaId": "", "url": f"https://{img}$_#.jpg",
                      "extraSmallUrl": f"https://{img}$_14.jpg", "mediumUrl": f"https://{img}$_82.jpg",
                      "largeUrl": f"https://{img}$_83.jpg", "extraExtraLargeUrl": f"https://{img}$_85.jpg"}],
        "reserved": False,
        "vipUrl": f"/v/auto-s/lotus/{item}-lotus-elise-1-8i-16v",
    }
