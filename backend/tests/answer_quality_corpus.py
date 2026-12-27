"""Synthetic household library and bilingual questions for the answer retrieval gate (spec 123).

Every name, number and amount is invented. Each question names the document that must come first and
a piece of text that the offered evidence must contain; None means nothing should be offered.
"""

FILLER = "\n".join(
    f"Clause {n}. Les parties conviennent des conditions générales applicables au présent document."
    for n in range(1, 260)
)

LIBRARY = {
    "edf": (
        "Facture EDF novembre 2026",
        (
            "EDF\nService clients\nFacture N 1023\nDate de facture 02/11/2026\nM. Exemple\n12 rue Inventée\n"
            "75000 Paris\nRéférence client 88\nContrat Tarif Bleu\nPériode du 01/09 au 31/10\nAbonnement 24,10\n"
            "Consommation 312 kWh\nContributions 9,80\nTVA 20 % 12,00\nTotal TTC 142,37 EUR\n"
            "Date limite de paiement 20/11/2026"
        ),
    ),
    "eau": (
        "Facture Veolia",
        (
            "Veolia Eau\nFacture d'eau\nCompte 1\nPériode du 01/06 au 30/11\nVolume 41 m3\nTotal TTC 61,00 EUR\n"
            "Prélèvement le 15/12/2026"
        ),
    ),
    "bail": (
        "Bail appartement",
        "CONTRAT DE LOCATION\nEntre les soussignés\nle bailleur\nle locataire\nArticle 1 Objet\n"
        "Article 2 Durée\ntrois ans\nArticle 5 Loyer\nLe loyer mensuel est de 1 150 euros\n"
        + FILLER
        + "\nArticle 7 Dépôt de garantie\nLe dépôt de garantie est fixé à 1 200 euros\nArticle 9 Congé\n"
        "Le locataire peut donner congé avec un préavis de trois mois",
    ),
    "axa": (
        "AXA car insurance 2026",
        (
            "AXA France\nPolicy number 7781\nHolder: Example\nVehicle: Clio\nCover start 01/01/2026\n"
            "Annual premium 612.00 EUR\nExcess 300 EUR\nExpiry date 31/12/2026\nAssistance 24/7: 01 00 00 00 00"
        ),
    ),
    "maif": (
        "Assurance habitation MAIF",
        (
            "MAIF\nAttestation d'assurance habitation\nSociétaire 5521\nCotisation annuelle 288,00 EUR\n"
            "Échéance annuelle 01/03/2027\nDégât des eaux: franchise 120 EUR"
        ),
    ),
    "boiler": (
        "Boiler repair invoice",
        (
            "Synthetic Heating Ltd\nInvoice 5512\n14 March 2026\nBoiler repair and pump replacement\n"
            "Labour 120.00\nParts 86.50\nAmount due 206.50 EUR\nWarranty on parts: 24 months"
        ),
    ),
    "internet": (
        "Contrat internet fibre",
        (
            "Opérateur Fictif\nOffre Fibre\nAbonnement mensuel 29,99 EUR\nEngagement 12 mois\n"
            "Frais de résiliation 49 EUR\nNuméro client 9090"
        ),
    ),
    "cantine": (
        "Cantine école",
        "Mairie\nRestauration scolaire\nEnfant: Exemple\nMois: octobre 2026\n16 repas\nMontant 58,40 EUR",
    ),
    "impot": (
        "Avis d'impôt 2026",
        (
            "Direction fictive des finances\nAvis d'impôt sur le revenu 2026\nNuméro fiscal INVENTE\n"
            "Reste à payer 834,00 EUR\nDate limite de paiement 16/09/2026"
        ),
    ),
    "vaccin": (
        "Carnet de vaccination",
        "Carnet de vaccination\nEnfant: Exemple\nDTP rappel le 12/05/2026\nProchain rappel mai 2031",
    ),
    "alquiler": (
        "Contrato de alquiler Valencia",
        (
            "Contrato de arrendamiento\nVivienda en Valencia\nRenta mensual 780 euros\nFianza 1 560 euros\n"
            "El contrato vence el 30/06/2028"
        ),
    ),
    "lave": (
        "Lave-linge garantie",
        (
            "Magasin Inventé\nLave-linge modèle Z9\nAcheté le 03/02/2025\nPrix 449,00 EUR\n"
            "Garantie jusqu'au 03/02/2030"
        ),
    ),
    "mutuelle": (
        "Mutuelle santé",
        "Mutuelle Fictive\nContrat santé famille\nCotisation mensuelle 96,20 EUR\nOptique: forfait 150 EUR",
    ),
}

QUESTIONS = [
    ("Quel est le montant total de la facture EDF ?", "edf", "142,37"),
    ("Combien je dois payer à EDF ?", "edf", "142,37"),
    (
        "Quelle est la date limite de paiement de la facture d'électricité EDF ?",
        "edf",
        "20/11/2026",
    ),
    ("Combien coûte l'abonnement EDF ?", "edf", "24,10"),
    ("How much is the EDF bill?", "edf", "142,37"),
    ("What is my electricity consumption?", "edf", "312 kWh"),
    ("Quel est le total de la facture d'eau ?", "eau", "61,00"),
    ("Quand est prélevée la facture Veolia ?", "eau", "15/12/2026"),
    ("How much was the water bill?", "eau", "61,00"),
    ("Quel est le préavis pour quitter mon appartement ?", "bail", "trois mois"),
    ("Quel est le montant du dépôt de garantie de mon bail ?", "bail", "1 200 euros"),
    ("What is the notice period in my lease?", "bail", "trois mois"),
    ("Quel est le loyer mensuel de l'appartement ?", "bail", "1 150"),
    ("When does my car insurance with AXA expire?", "axa", "31/12/2026"),
    ("Quelle est la franchise de l'assurance auto AXA ?", "axa", "Excess 300"),
    ("How much is the car insurance premium?", "axa", "612.00"),
    ("Quand expire l'assurance de la voiture ?", "axa", "31/12/2026"),
    ("Quelle est la date d'échéance de l'assurance habitation ?", "maif", "01/03/2027"),
    ("Combien coûte la cotisation MAIF ?", "maif", "288,00"),
    ("When does the home insurance expire?", "maif", "01/03/2027"),
    ("Quelle est la franchise pour un dégât des eaux ?", "maif", "120 EUR"),
    ("How much did I pay for the boiler repair in March?", "boiler", "206.50"),
    ("Combien a coûté la réparation de la chaudière ?", "boiler", "206.50"),
    ("What is the warranty on the boiler parts?", "boiler", "24 months"),
    ("Combien coûte l'abonnement internet par mois ?", "internet", "29,99"),
    ("Quels sont les frais de résiliation de la fibre ?", "internet", "49 EUR"),
    ("How long is the internet contract commitment?", "internet", "12 mois"),
    ("Combien coûte la cantine en octobre ?", "cantine", "58,40"),
    ("Combien de repas à la cantine ?", "cantine", "16 repas"),
    ("Combien d'impôts reste-t-il à payer ?", "impot", "834,00"),
    ("What is the deadline to pay my income tax?", "impot", "16/09/2026"),
    ("À quelle date est le prochain rappel de vaccin ?", "vaccin", "mai 2031"),
    ("When is the next vaccination booster?", "vaccin", "mai 2031"),
    ("¿Cuándo vence mi contrato de alquiler?", "alquiler", "30/06/2028"),
    ("¿Cuánto es la fianza del piso en Valencia?", "alquiler", "1 560"),
    ("Jusqu'à quand le lave-linge est-il sous garantie ?", "lave", "03/02/2030"),
    ("Quel était le prix du lave-linge ?", "lave", "449,00"),
    ("Combien coûte la mutuelle santé ?", "mutuelle", "96,20"),
    ("Quel est le forfait optique de la mutuelle ?", "mutuelle", "150 EUR"),
    ("Quel temps fera-t-il demain à Lisbonne ?", None, None),
    ("Who won the football match?", None, None),
]

# Written before the vocabulary was looked at again and not used to tune it: a measure, not a gate on
# each question. The two known misses are "washing machine" and "complémentaire santé".
HELD_OUT = [
    ("Quel est mon numéro de sociétaire MAIF ?", "maif", "5521"),
    ("À combien s'élève la TVA sur ma facture d'électricité ?", "edf", "12,00"),
    ("How long is my lease?", "bail", "trois ans"),
    ("What's the assistance phone number for the car?", "axa", "01 00 00"),
    ("Combien de volume d'eau avons-nous consommé ?", "eau", "41 m3"),
    ("How much do we pay for school meals?", "cantine", "58,40"),
    ("When did we buy the washing machine?", "lave", "03/02/2025"),
    ("Quel est mon numéro de client fibre ?", "internet", "9090"),
    ("¿Cuánto pago de alquiler al mes?", "alquiler", "780"),
    ("Qui est l'opérateur internet ?", "internet", "Opérateur"),
    ("Which pump work was done on the boiler?", "boiler", "pump replacement"),
    ("Combien nous coûte la complémentaire santé ?", "mutuelle", "96,20"),
    ("Combien je paie de loyer ?", "bail", "1 150"),
    ("Quand dois-je payer mes impôts ?", "impot", "16/09/2026"),
    ("Quelle est la date du rappel DTP ?", "vaccin", "12/05/2026"),
    ("How much is the rent in Valencia?", "alquiler", "780"),
]
