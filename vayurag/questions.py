"""Questions for measuring retrieval. A passage answers a question if `answer`
matches its text. Written by the project author after reading the documents, so
they favour facts that are in there; they say how well search finds them, not
how often a user's question has an answer at all."""

QUESTIONS = [
    # (question, regular expression the answering passage must match)
    ("What is the WHO yearly limit for fine particles?", r"annual guideline value for PM2\.5 is 5|PM2\.5.{0,60}[Aa]nnual.{0,30}\b5\b"),
    ("What daily PM2.5 level does India's own standard allow?", r"PM2\.5 at 40 .{0,60}60"),
    ("Can a city meet Indian rules and still breach WHO advice?", r"legally compliant"),
    ("How high can carbon monoxide be over a day under WHO advice?", r"carbon monoxide.{0,90}4 ?mg"),
    ("Why did WHO lower the nitrogen dioxide annual value?", r"nitrogen dioxide AQG level of 10|annual guideline value for nitrogen dioxide"),
    ("What are the stepping stone targets for countries far above the guideline?", r"interim targets?.{0,160}(guide|reduction)"),
    ("Does WHO set a numeric limit for soot or black carbon?", r"black carbon.{0,250}(insufficient|good practice)|insufficient.{0,200}black carbon"),
    ("What should authorities do about very small particles that have no limit yet?", r"ultrafine particles.{0,200}(good practice|measure|monitor)|(measure|monitor).{0,120}ultrafine"),
    ("Are the WHO air quality guidelines binding law?", r"not legally binding"),
    ("Do the WHO guidelines cover wearing respirators or using purifiers?", r"personal respiratory protection"),
    ("How many early deaths are linked to indoor and outdoor air pollution together?", r"7 million"),
    ("Is washing streets a good way to cut road dust?", r"street cleaning"),
    ("Which mask helps against particles?", r"N95"),
    ("When should I wear a protective mask outdoors in India?", r"(poor to severe|AQI ?.?.?200).{0,160}N95|N95.{0,200}AQI"),
    ("Is it harmful to light crackers or burn leaves?", r"burnins firecrackers|[Aa]void burning"),
    ("What fuels cause indoor smoke in Indian homes?", r"chulhas|dung, kerosene"),
    ("What did India aim to cut particle levels by under its clean air plan?", r"20.{0,6}30 ?%.{0,60}reduc|reduc.{0,20}20.{0,6}30 ?%"),
    ("Which base year does the national clean air plan compare against?", r"2017 as the base year"),
    ("What is a non-attainment city?", r"[Nn]on.?[Aa]ttainment [Cc]it.{0,200}(exceed|violat|not meet)|(exceed|violat|not meet).{0,200}[Nn]on.?[Aa]ttainment"),
    ("Why does the Pollution Board monitor ambient air?", r"prescribed ambient air quality standards are violated"),
    ("At what time of day is ozone worst?", r"afternoon and early evening"),
    ("How can I lower my ozone exposure on a hot day?", r"reduce your exposure to ozone"),
    ("Above which index value does air turn unhealthy for sensitive people?", r"AQI values are above 100|above 100.{0,120}sensitive"),
    ("Who counts as a sensitive group when ozone is high?", r"People with lung disease, such as asthma; children"),
    ("How are pollutant concentrations rounded before the index is worked out?", r"truncate"),
    ("How is the current index estimated from hourly readings?", r"NowCast"),
    ("Which vehicle restrictions were extended to Sonipat?", r"Sonipat"),
    ("When do generator set restrictions now start in Delhi's action plan?", r"DG [Ss]ets"),
    ("Should people stop exercising outside during a dust storm?", r"refraining from exercise|outdoor exercise"),
    ("Can people with asthma do anything when pollution spikes?", r"asthma.{0,250}(avoid|reduce|plan)|avoid.{0,200}asthma"),
]
