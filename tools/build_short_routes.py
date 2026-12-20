"""Build cyberpad/journeys_short.json: landmark-to-landmark city walks with REAL walking distances.

Distances come from OpenStreetMap foot routing (routing.openstreetmap.de, FOSSGIS). Only landmark
coordinates are sent. Run once when the list changes:  .venv/bin/python tools/build_short_routes.py
A sanity check rejects routes whose walking distance is implausible versus the straight line
(usually a wrong coordinate), so they can be fixed rather than shipped.
"""

import json
import math
import pathlib
import sys
import time
import urllib.request

OUT = pathlib.Path(__file__).resolve().parents[1] / "cyberpad" / "journeys_short.json"
ROUTER = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/{},{};{},{}?overview=false"

# (city, flag, from, lat, lon, to, lat, lon)
R = [
    ("Paris", "🇫🇷", "Louvre", 48.8606, 2.3376, "Eiffel Tower", 48.8584, 2.2945),
    ("Paris", "🇫🇷", "Notre-Dame", 48.8530, 2.3499, "Sacré-Cœur", 48.8867, 2.3431),
    ("Paris", "🇫🇷", "Arc de Triomphe", 48.8738, 2.2950, "Place de la Concorde", 48.8656, 2.3212),
    ("Paris", "🇫🇷", "Panthéon", 48.8462, 2.3458, "Musée d'Orsay", 48.8600, 2.3266),
    ("Paris", "🇫🇷", "Centre Pompidou", 48.8606, 2.3522, "Père Lachaise Cemetery", 48.8614, 2.3933),
    ("London", "🇬🇧", "Big Ben", 51.5007, -0.1246, "Tower Bridge", 51.5055, -0.0754),
    ("London", "🇬🇧", "Buckingham Palace", 51.5014, -0.1419, "British Museum", 51.5194, -0.1270),
    ("London", "🇬🇧", "St Paul's Cathedral", 51.5138, -0.0984, "Tate Modern", 51.5076, -0.0994),
    ("London", "🇬🇧", "Trafalgar Square", 51.5080, -0.1281, "Camden Market", 51.5413, -0.1460),
    ("London", "🇬🇧", "Hyde Park Corner", 51.5027, -0.1527, "Notting Hill Gate", 51.5091, -0.1965),
    ("London", "🇬🇧", "Greenwich Observatory", 51.4769, -0.0005, "Canary Wharf", 51.5054, -0.0235),
    ("New York", "🇺🇸", "DUMBO, over the Brooklyn Bridge", 40.7033, -73.9881, "City Hall", 40.7128, -74.0060),
    ("New York", "🇺🇸", "Times Square", 40.7580, -73.9855, "Bethesda Fountain, Central Park", 40.7740, -73.9708),
    ("New York", "🇺🇸", "Empire State Building", 40.7484, -73.9857, "Washington Square Park", 40.7308, -73.9973),
    ("New York", "🇺🇸", "High Line, Gansevoort St", 40.7398, -74.0080, "Hudson Yards", 40.7536, -74.0019),
    ("New York", "🇺🇸", "Charging Bull", 40.7055, -74.0134, "One World Trade Center", 40.7127, -74.0134),
    ("New York", "🇺🇸", "The Met", 40.7794, -73.9632, "Natural History Museum", 40.7813, -73.9740),
    ("Rome", "🇮🇹", "Colosseum", 41.8902, 12.4922, "Trevi Fountain", 41.9009, 12.4833),
    ("Rome", "🇮🇹", "Pantheon", 41.8986, 12.4769, "St Peter's Basilica", 41.9022, 12.4539),
    ("Rome", "🇮🇹", "Spanish Steps", 41.9060, 12.4828, "Piazza Navona", 41.8992, 12.4731),
    ("Rome", "🇮🇹", "Circus Maximus", 41.8861, 12.4851, "Santa Maria in Trastevere", 41.8894, 12.4700),
    ("Barcelona", "🇪🇸", "Sagrada Família", 41.4036, 2.1744, "Park Güell", 41.4145, 2.1527),
    ("Barcelona", "🇪🇸", "Plaça de Catalunya", 41.3870, 2.1700, "Columbus Monument, down La Rambla", 41.3758, 2.1778),
    ("Barcelona", "🇪🇸", "Casa Batlló", 41.3916, 2.1649, "Barceloneta Beach", 41.3784, 2.1925),
    ("Barcelona", "🇪🇸", "Camp Nou", 41.3809, 2.1228, "Montjuïc Castle", 41.3637, 2.1660),
    ("Amsterdam", "🇳🇱", "Rijksmuseum", 52.3600, 4.8852, "Anne Frank House", 52.3752, 4.8840),
    ("Amsterdam", "🇳🇱", "Centraal Station", 52.3791, 4.9003, "Vondelpark", 52.3580, 4.8686),
    ("Berlin", "🇩🇪", "Brandenburg Gate", 52.5163, 13.3777, "TV Tower, Alexanderplatz", 52.5208, 13.4094),
    ("Berlin", "🇩🇪", "Checkpoint Charlie", 52.5075, 13.3904, "East Side Gallery", 52.5050, 13.4397),
    ("Berlin", "🇩🇪", "Reichstag", 52.5186, 13.3762, "Victory Column", 52.5145, 13.3501),
    ("Prague", "🇨🇿", "Old Town Square", 50.0875, 14.4213, "Prague Castle, over Charles Bridge", 50.0909, 14.4005),
    ("Prague", "🇨🇿", "Charles Bridge", 50.0865, 14.4114, "Vyšehrad", 50.0645, 14.4180),
    ("Vienna", "🇦🇹", "St. Stephen's Cathedral", 48.2085, 16.3731, "Schönbrunn Palace", 48.1845, 16.3122),
    ("Vienna", "🇦🇹", "Hofburg", 48.2066, 16.3655, "Prater Giant Ferris Wheel", 48.2166, 16.3958),
    ("Budapest", "🇭🇺", "Parliament", 47.5071, 19.0456, "Buda Castle", 47.4962, 19.0399),
    ("Budapest", "🇭🇺", "Chain Bridge", 47.4990, 19.0476, "Heroes' Square", 47.5149, 19.0779),
    ("Istanbul", "🇹🇷", "Hagia Sophia", 41.0086, 28.9802, "Grand Bazaar", 41.0107, 28.9680),
    ("Istanbul", "🇹🇷", "Blue Mosque", 41.0054, 28.9768, "Galata Tower", 41.0256, 28.9741),
    ("Athens", "🇬🇷", "Acropolis", 37.9715, 23.7257, "Panathenaic Stadium", 37.9683, 23.7411),
    ("Athens", "🇬🇷", "Syntagma Square", 37.9755, 23.7348, "Lycabettus Hill", 37.9819, 23.7433),
    ("Lisbon", "🇵🇹", "Praça do Comércio", 38.7075, -9.1364, "Belém Tower", 38.6916, -9.2160),
    ("Lisbon", "🇵🇹", "São Jorge Castle", 38.7139, -9.1335, "Miradouro de São Pedro de Alcântara", 38.7155, -9.1442),
    ("Madrid", "🇪🇸", "Puerta del Sol", 40.4169, -3.7035, "Prado Museum", 40.4138, -3.6921),
    ("Madrid", "🇪🇸", "Royal Palace", 40.4180, -3.7143, "Crystal Palace, Retiro Park", 40.4136, -3.6824),
    ("Venice", "🇮🇹", "Santa Lucia station", 45.4410, 12.3210, "Rialto Bridge", 45.4380, 12.3359),
    ("Venice", "🇮🇹", "Rialto Bridge", 45.4380, 12.3359, "St Mark's Square", 45.4342, 12.3388),
    ("Florence", "🇮🇹", "Duomo", 43.7731, 11.2560, "Ponte Vecchio", 43.7680, 11.2531),
    ("Florence", "🇮🇹", "Ponte Vecchio", 43.7680, 11.2531, "Piazzale Michelangelo", 43.7629, 11.2650),
    ("Edinburgh", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "Edinburgh Castle", 55.9486, -3.1999, "Holyrood Palace, down the Royal Mile", 55.9527, -3.1722),
    ("Edinburgh", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "Holyrood Palace", 55.9527, -3.1722, "Arthur's Seat", 55.9441, -3.1618),
    ("Dublin", "🇮🇪", "Trinity College", 53.3438, -6.2546, "Guinness Storehouse", 53.3419, -6.2867),
    ("Copenhagen", "🇩🇰", "Tivoli Gardens", 55.6737, 12.5681, "The Little Mermaid", 55.6929, 12.5993),
    ("Copenhagen", "🇩🇰", "Nyhavn", 55.6798, 12.5911, "Christiania", 55.6736, 12.5983),
    ("Stockholm", "🇸🇪", "Royal Palace, Gamla Stan", 59.3268, 18.0717, "Vasa Museum", 59.3280, 18.0914),
    ("Oslo", "🇳🇴", "Opera House", 59.9075, 10.7531, "Vigeland Park", 59.9270, 10.7003),
    ("Helsinki", "🇫🇮", "Helsinki Cathedral", 60.1700, 24.9522, "Temppeliaukio Rock Church", 60.1729, 24.9251),
    ("Moscow", "🇷🇺", "Red Square", 55.7539, 37.6208, "Gorky Park", 55.7298, 37.6011),
    ("St Petersburg", "🇷🇺", "Hermitage", 59.9398, 30.3146, "Church of the Savior on Spilled Blood", 59.9400, 30.3288),
    ("St Petersburg", "🇷🇺", "Hermitage", 59.9398, 30.3146, "Peter and Paul Fortress", 59.9500, 30.3167),
    ("Kraków", "🇵🇱", "Main Market Square", 50.0617, 19.9373, "Wawel Castle", 50.0541, 19.9354),
    ("Warsaw", "🇵🇱", "Old Town Market Square", 52.2497, 21.0122, "Palace of Culture and Science", 52.2318, 21.0060),
    ("Brussels", "🇧🇪", "Grand-Place", 50.8467, 4.3525, "Atomium", 50.8949, 4.3415),
    ("Bruges", "🇧🇪", "Market Square", 51.2089, 3.2242, "Minnewater", 51.2016, 3.2245),
    ("Munich", "🇩🇪", "Marienplatz", 48.1374, 11.5755, "Chinese Tower, English Garden", 48.1527, 11.5920),
    ("Hamburg", "🇩🇪", "Elbphilharmonie", 53.5413, 9.9841, "Hamburg Rathaus", 53.5503, 9.9925),
    ("Cologne", "🇩🇪", "Cologne Cathedral", 50.9413, 6.9583, "Chocolate Museum", 50.9322, 6.9645),
    ("Zurich", "🇨🇭", "Hauptbahnhof", 47.3779, 8.5403, "Lake Zurich, Bürkliplatz", 47.3667, 8.5410),
    ("Geneva", "🇨🇭", "Jet d'Eau", 46.2073, 6.1557, "Palais des Nations", 46.2265, 6.1405),
    ("Salzburg", "🇦🇹", "Mozart's Birthplace", 47.8000, 13.0438, "Mirabell Gardens", 47.8057, 13.0420),
    ("Kyiv", "🇺🇦", "Maidan Nezalezhnosti", 50.4501, 30.5234, "Kyiv Pechersk Lavra", 50.4344, 30.5574),
    ("Tallinn", "🇪🇪", "Town Hall Square", 59.4372, 24.7453, "Kadriorg Palace", 59.4385, 24.7907),
    ("Vilnius", "🇱🇹", "Gediminas Tower", 54.6867, 25.2908, "Gates of Dawn", 54.6742, 25.2895),
    ("Split", "🇭🇷", "Diocletian's Palace", 43.5081, 16.4402, "Marjan Hill viewpoint", 43.5094, 16.4290),
    ("Santorini", "🇬🇷", "Fira", 36.4166, 25.4324, "Oia, along the caldera", 36.4618, 25.3753),
    ("Cinque Terre", "🇮🇹", "Monterosso", 44.1460, 9.6547, "Vernazza, on the coastal trail", 44.1349, 9.6838),
    ("Seville", "🇪🇸", "Seville Cathedral", 37.3858, -5.9931, "Plaza de España", 37.3772, -5.9869),
    ("Granada", "🇪🇸", "Alhambra", 37.1761, -3.5881, "Mirador de San Nicolás", 37.1811, -3.5927),
    ("Porto", "🇵🇹", "Ribeira", 41.1407, -8.6133, "Livraria Lello", 41.1469, -8.6149),
    ("Naples", "🇮🇹", "Piazza del Plebiscito", 40.8359, 14.2488, "Castel Sant'Elmo", 40.8437, 14.2386),
    ("Milan", "🇮🇹", "Duomo di Milano", 45.4641, 9.1919, "Sforza Castle", 45.4705, 9.1794),
    ("Pisa", "🇮🇹", "Pisa Centrale", 43.7085, 10.3986, "Leaning Tower", 43.7230, 10.3966),
    ("Nice", "🇫🇷", "Hotel Negresco", 43.6950, 7.2580, "Castle Hill", 43.6950, 7.2810),
    ("Monaco", "🇲🇨", "Monte Carlo Casino", 43.7393, 7.4277, "Prince's Palace", 43.7313, 7.4200),
    ("Reykjavík", "🇮🇸", "Hallgrímskirkja", 64.1417, -21.9266, "Harpa", 64.1504, -21.9325),
    ("Tokyo", "🇯🇵", "Shibuya Crossing", 35.6595, 139.7005, "Meiji Shrine", 35.6764, 139.6993),
    ("Tokyo", "🇯🇵", "Tokyo Station", 35.6812, 139.7671, "Imperial Palace East Gardens", 35.6852, 139.7528),
    ("Tokyo", "🇯🇵", "Senso-ji", 35.7148, 139.7967, "Tokyo Skytree", 35.7101, 139.8107),
    ("Tokyo", "🇯🇵", "Tokyo Tower", 35.6586, 139.7454, "Roppongi Hills", 35.6605, 139.7292),
    ("Kyoto", "🇯🇵", "Kiyomizu-dera", 34.9949, 135.7850, "Yasaka Shrine, Gion", 35.0037, 135.7788),
    ("Kyoto", "🇯🇵", "Kinkaku-ji", 35.0394, 135.7292, "Ryoan-ji", 35.0345, 135.7183),
    ("Kyoto", "🇯🇵", "Togetsukyo Bridge", 35.0130, 135.6779, "Arashiyama Bamboo Grove", 35.0170, 135.6713),
    ("Osaka", "🇯🇵", "Osaka Castle", 34.6873, 135.5262, "Dotonbori", 34.6687, 135.5013),
    ("Nara", "🇯🇵", "Todai-ji", 34.6890, 135.8398, "Kasuga Taisha", 34.6812, 135.8484),
    ("Hiroshima", "🇯🇵", "Atomic Bomb Dome", 34.3955, 132.4536, "Hiroshima Castle", 34.4027, 132.4592),
    ("Seoul", "🇰🇷", "Gyeongbokgung Palace", 37.5796, 126.9770, "N Seoul Tower", 37.5512, 126.9882),
    ("Beijing", "🇨🇳", "Tiananmen Square", 39.9055, 116.3976, "Jingshan Park", 39.9250, 116.3966),
    ("Shanghai", "🇨🇳", "The Bund", 31.2400, 121.4900, "Yu Garden", 31.2272, 121.4921),
    ("Hong Kong", "🇭🇰", "Star Ferry, Tsim Sha Tsui", 22.2937, 114.1688, "Temple Street Night Market", 22.3080, 114.1700),
    ("Taipei", "🇹🇼", "Taipei 101", 25.0340, 121.5645, "Elephant Mountain", 25.0275, 121.5765),
    ("Singapore", "🇸🇬", "Merlion", 1.2868, 103.8545, "Gardens by the Bay", 1.2816, 103.8636),
    ("Singapore", "🇸🇬", "Raffles Hotel", 1.2949, 103.8545, "Buddha Tooth Relic Temple", 1.2816, 103.8443),
    ("Kuala Lumpur", "🇲🇾", "Petronas Towers", 3.1579, 101.7116, "Merdeka Square", 3.1478, 101.6935),
    ("Bangkok", "🇹🇭", "Grand Palace", 13.7500, 100.4913, "Khao San Road", 13.7590, 100.4975),
    ("Hanoi", "🇻🇳", "Hoan Kiem Lake", 21.0288, 105.8525, "Temple of Literature", 21.0294, 105.8355),
    ("Siem Reap", "🇰🇭", "Angkor Wat", 13.4125, 103.8670, "Bayon Temple", 13.4412, 103.8590),
    ("Ubud", "🇮🇩", "Sacred Monkey Forest", -8.5187, 115.2585, "Ubud Palace", -8.5069, 115.2625),
    ("Mumbai", "🇮🇳", "Gateway of India", 18.9220, 72.8347, "Chhatrapati Shivaji Terminus", 18.9398, 72.8355),
    ("New Delhi", "🇮🇳", "India Gate", 28.6129, 77.2295, "Rashtrapati Bhavan", 28.6143, 77.1994),
    ("Agra", "🇮🇳", "Taj Mahal", 27.1751, 78.0421, "Agra Fort", 27.1795, 78.0211),
    ("Varanasi", "🇮🇳", "Dashashwamedh Ghat", 25.3070, 83.0104, "Assi Ghat, along the Ganges", 25.2900, 83.0066),
    ("Dubai", "🇦🇪", "Burj Khalifa", 25.1972, 55.2744, "Museum of the Future", 25.2192, 55.2820),
    ("Jerusalem", "🇮🇱", "Jaffa Gate", 31.7767, 35.2276, "Mount of Olives", 31.7780, 35.2441),
    ("Giza", "🇪🇬", "Grand Egyptian Museum", 29.9947, 31.1199, "Great Pyramid", 29.9792, 31.1342),
    ("Marrakech", "🇲🇦", "Jemaa el-Fnaa", 31.6258, -7.9891, "Jardin Majorelle", 31.6417, -8.0033),
    ("Cape Town", "🇿🇦", "V&A Waterfront", -33.9036, 18.4207, "Company's Garden", -33.9266, 18.4171),
    ("Sydney", "🇦🇺", "Opera House", -33.8568, 151.2153, "Milsons Point, over the Harbour Bridge", -33.8475, 151.2112),
    ("Sydney", "🇦🇺", "Bondi Beach", -33.8915, 151.2767, "Coogee Beach, on the coastal walk", -33.9205, 151.2577),
    ("Melbourne", "🇦🇺", "Flinders Street Station", -37.8183, 144.9671, "Royal Botanic Gardens", -37.8304, 144.9796),
    ("Auckland", "🇳🇿", "Sky Tower", -36.8485, 174.7622, "Mount Eden summit", -36.8767, 174.7639),
    ("Wellington", "🇳🇿", "Te Papa", -41.2905, 174.7820, "Mount Victoria Lookout", -41.2960, 174.7943),
    ("Rio de Janeiro", "🇧🇷", "Leme", -22.9638, -43.1680, "Copacabana Fort, the length of the beach", -22.9866, -43.1879),
    ("Buenos Aires", "🇦🇷", "Obelisco", -34.6037, -58.3816, "Caminito, La Boca", -34.6390, -58.3626),
    ("Cusco", "🇵🇪", "Plaza de Armas", -13.5164, -71.9785, "Sacsayhuamán", -13.5094, -71.9819),
    ("Cartagena", "🇨🇴", "Clock Tower", 10.4229, -75.5503, "Castillo San Felipe", 10.4227, -75.5396),
    ("Mexico City", "🇲🇽", "Zócalo", 19.4326, -99.1332, "Angel of Independence", 19.4270, -99.1677),
    ("Havana", "🇨🇺", "El Capitolio", 23.1352, -82.3596, "Plaza de la Catedral", 23.1418, -82.3519),
    ("San Francisco", "🇺🇸", "Ferry Building", 37.7955, -122.3937, "Coit Tower", 37.8024, -122.4058),
    ("San Francisco", "🇺🇸", "Pier 39", 37.8087, -122.4098, "Lombard Street", 37.8021, -122.4187),
    ("San Francisco", "🇺🇸", "Golden Gate Bridge, south end", 37.8078, -122.4750, "Vista Point, north end", 37.8324, -122.4795),
    ("Los Angeles", "🇺🇸", "Hollywood & Highland", 34.1016, -118.3387, "Griffith Observatory", 34.1184, -118.3004),
    ("Los Angeles", "🇺🇸", "Santa Monica Pier", 34.0094, -118.4973, "Venice Beach", 33.9850, -118.4695),
    ("Chicago", "🇺🇸", "Cloud Gate", 41.8827, -87.6233, "Navy Pier", 41.8917, -87.6086),
    ("Washington, D.C.", "🇺🇸", "Lincoln Memorial", 38.8893, -77.0502, "US Capitol, along the National Mall", 38.8899, -77.0091),
    ("Boston", "🇺🇸", "Boston Common", 42.3550, -71.0656, "Bunker Hill Monument, on the Freedom Trail", 42.3763, -71.0608),
    ("Seattle", "🇺🇸", "Pike Place Market", 47.6097, -122.3422, "Space Needle", 47.6205, -122.3493),
    ("New Orleans", "🇺🇸", "Jackson Square", 29.9574, -90.0629, "Lafayette Cemetery, Garden District", 29.9285, -90.0850),
    ("Las Vegas", "🇺🇸", "Welcome to Las Vegas sign", 36.0820, -115.1728, "Bellagio Fountains", 36.1126, -115.1767),
    ("Philadelphia", "🇺🇸", "Liberty Bell", 39.9496, -75.1503, "Rocky Steps", 39.9656, -75.1810),
    ("Miami Beach", "🇺🇸", "Lummus Park", 25.7810, -80.1300, "South Pointe Pier", 25.7647, -80.1316),
    ("Honolulu", "🇺🇸", "Duke Kahanamoku Statue, Waikiki", 21.2760, -157.8270, "Diamond Head Crater", 21.2620, -157.8060),
    ("Toronto", "🇨🇦", "CN Tower", 43.6426, -79.3871, "Casa Loma", 43.6780, -79.4094),
    ("Montreal", "🇨🇦", "Notre-Dame Basilica", 45.5045, -73.5562, "Mount Royal Chalet", 45.5034, -73.5874),
    ("Vancouver", "🇨🇦", "Canada Place", 49.2888, -123.1111, "Totem Poles, Stanley Park", 49.2992, -123.1203),
    ("Quebec City", "🇨🇦", "Château Frontenac", 46.8119, -71.2050, "Plains of Abraham", 46.8030, -71.2160),
]


def haversine(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def route_km(a, b, c, d):
    req = urllib.request.Request(ROUTER.format(b, a, d, c), headers={"User-Agent": "cyberpad-route-builder"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    if j.get("code") != "Ok":
        raise RuntimeError(j.get("code"))
    snap = max(w["distance"] for w in j["waypoints"])  # metres from our point to the nearest path
    return j["routes"][0]["distance"] / 1000, snap


def main():
    out, bad = [], []
    for city, flag, fa, flat, flon, ta, tlat, tlon in R:
        straight = haversine(flat, flon, tlat, tlon)
        try:
            km, snap = route_km(flat, flon, tlat, tlon)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{city}: {fa} → {ta}: router error {e}")
            continue
        ratio = km / straight if straight else 9
        ok = 0.4 <= km <= 13 and 0.95 <= ratio <= 2.0 and snap < 250
        line = f"{city:16} {fa} → {ta}: {km:.2f} km (straight {straight:.2f}, ×{ratio:.2f}, snap {snap:.0f} m)"
        print(("  " if ok else "!! ") + line, flush=True)
        if ok:
            out.append({"city": city, "flag": flag, "from": fa, "to": ta, "km": round(km, 2)})
        else:
            bad.append(line)
        time.sleep(1.1)  # be gentle with the free FOSSGIS service
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"\nwrote {len(out)} routes to {OUT}; rejected {len(bad)}")
    for b in bad:
        print("REJECTED", b)
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
