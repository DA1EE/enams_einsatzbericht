"""Weboberfläche zum Starten des Berichtsgenerators (python -m enams.starter).

Ein kleiner Server nur auf 127.0.0.1: Formular für die Optionen von python -m enams.bericht (Einsatz oder Zeitraum,
Gerätebuch, KI-Auswertung, Rohdaten, neue Version eines bestehenden Berichts …), Start im Hintergrund, Ausgabe live im
Browser und am Ende Links zu den erzeugten Dateien. Der Bericht selbst entsteht wie auf der Kommandozeile; die Seite
zeigt den Befehl dazu an.
"""
