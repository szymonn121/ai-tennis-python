# AI Tennis

Natywna gra desktopowa w Pythonie: Panda3D rysuje kort 3D, a MediaPipe Pose i OpenCV lokalnie odczytują ruch gracza z kamery. Zawodnik pomaga ustawić się do piłki, lecz odbicie następuje dopiero po wykryciu zamachu gracza.

## Uruchomienie na Windows

Zalecany jest 64-bitowy Python 3.11 oraz Windows 10 lub 11. Zależności mają przypięte wersje, w tym wydanie MediaPipe z gotowymi kołami dla CPythona 3.11 na Windows.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

W PowerShell, jeśli system blokuje aktywację środowiska, uruchom grę bez aktywowania go:

```powershell
.\.venv\Scripts\python.exe main.py
```

MediaPipe Pose jest dostarczany w pakiecie i nie wymaga osobnego pobierania pliku modelu. Po instalacji zależności gra nie używa internetu. Obraz kamery ani dane ciała nie opuszczają komputera i nie są zapisywane na dysku.

## Pierwsza konfiguracja kamery

1. W menu wybierz tryb i poziom trudności.
2. Kliknij **Odśwież listę kamer**, aby sprawdzić urządzenia 0–7. Wybierz numer kamery dla gracza 1; w lokalnym multiplayerze wskaż też kamerę gracza 2.
3. Wybierz **wspólna kamera**, jeśli jedna kamera widzi obie osoby. Osoba po lewej stronie obrazu jest graczem 1, a osoba po prawej — graczem 2. Przy dwóch kamerach wyłącz opcję wspólną.
4. Po wykryciu kamery gra uruchamia lokalny podgląd i śledzenie. Obraz jest obracany o 180° przed podglądem i analizą; punkty barków, łokci, nadgarstków i bioder pojawią się na sylwetce. Kamerę można zatrzymać przyciskiem w menu.
5. Kalibracja jest opcjonalna, ale poprawia ustawienie bazowe. Stań niemal cały w kadrze, przyjmij pozycję gotowości, a następnie wykonaj po kolei forehand, backhand i serwis zgodnie z komunikatami. Każdy gracz kalibruje się osobno.
6. Kliknij **Rozpocznij mecz**. Kamera pracuje w osobnym wątku; gra korzysta z najnowszej klatki, więc nie odtwarza opóźnionej kolejki.

Podgląd można zatrzymać w menu. Jeśli kamera lub biblioteka śledząca jest niedostępna, menu pokaże powód, a mecz nadal można rozegrać klawiaturą.

## Sterowanie ruchem

Stań około 1,5–2,5 m od kamery. Ustaw ją tak, żeby w podglądzie było widać głowę, barki, biodra i obie dłonie. Obraz jest automatycznie obracany o 180°, więc sylwetka powinna być pionowo. Trzymaj dominującą rękę w kadrze.

- **Ustawienie zawodnika:** przesuń tułów w lewo albo prawo. Postać pomaga dobiec do przewidywanego miejsca piłki.
- **Serwis:** gdy wynik wskazuje, że serwujesz, unieś dominującą dłoń nad głowę, wyżej niż bark, a następnie wykonaj jeden szybki zamach w dół i do przodu. Nie trzeba podrzucać prawdziwej piłki. W fazie serwisu każdy rozpoznany szybki zamach rozpoczyna serwis, nawet jeśli kamera nazwie go forehandem lub backhandem.
- **Forehand:** zacznij z dominującą ręką odsuniętą na swoją stronę przy biodrze lub barku. Szybko przeprowadź ją przed tułowiem w stronę środka i dalej na drugą stronę.
- **Backhand:** zacznij z ręką po przeciwnej stronie tułowia, a następnie szybko przeprowadź ją przed sobą w stronę dominującej ręki.
- **Pełny zamach:** odprowadź rękę na bok, przytrzymaj pozycję i wykonaj szybki ruch całym przedramieniem przez tułów. Samo machnięcie nadgarstkiem ani kołysanie tułowiem nie powinny zaliczyć odbicia.
- **Odbicie:** poczekaj, aż piłka przejdzie nad siatką na Twoją stronę. Zamachnij się, kiedy jest blisko zawodnika, mniej więcej na wysokości pasa lub klatki. Zamach przedwcześnie, poza zasięgiem albo po minięciu piłki nie odbije jej; komunikat na ekranie podpowie przyczynę.
- Ruch nadgarstka musi być wyraźny i szybki. Krótkie machnięcie samą dłonią może nie zostać wykryte; użyj przedramienia i trzymaj rękę widoczną.
- Ustawienie lewej lub prawej ręki wpływa na interpretację forehandu i backhandu. `H` przełącza rękę gracza 1; `Shift+H` gracza 2.

## Sterowanie klawiaturą

Klawiatura jest trybem awaryjnym i pomocą do sprawdzania gry; głównym sterowaniem pozostaje kamera.

| Klawisz | Działanie |
| --- | --- |
| `A/D` lub `←/→` | Ruch gracza 1 w lewo i prawo |
| `W/S` lub `↑/↓` | Ruch gracza 1 do przodu i do tyłu |
| `Spacja` | Serwis albo ręczne odbicie gracza 1 |
| `J/L` | Ruch gracza 2 w lewo i prawo |
| `I/K` | Ruch gracza 2 do przodu i do tyłu |
| `Enter` | Serwis albo ręczne odbicie gracza 2 w lokalnym multiplayerze |
| `1` / `2` | Demonstracyjnie przyznaj punkt graczowi 1 / 2 |
| `R` | Rozpocznij mecz od nowa |
| `H` / `Shift+H` | Zmień dominującą rękę gracza 1 / 2 |
| `Esc` | Otwórz lub zamknij menu w trakcie meczu |

## Tryby i punktacja

- **Gra z AI:** przeciwnik ustawia się do piłki, odbija ją i popełnia błędy zależne od poziomu: łatwy, normalny, trudny lub ekspert.
- **Lokalny multiplayer:** dwie osoby grają na jednym komputerze. Każda wykonuje własny zamach i ma osobne ustawienie ręki oraz kalibrację.
- **Trening:** piłki są podawane bez punktacji; interfejs pokazuje jakość zamachu.
- **Samouczek:** sześć ćwiczeń prowadzonych przez kamerę: ustawienie w kadrze, ruch, przygotowanie ręki, forehand, backhand i serwis. Po ćwiczeniach można kontynuować swobodny trening.

Gra liczy punkty `0–15–30–40`, równowagę i przewagę, gemy z przewagą dwóch punktów, sety do sześciu gemów z różnicą dwóch lub tie-break przy `6:6`, a mecz do dwóch wygranych setów. Serwujący zmienia się po gemie, a pola serwisowe zmieniają stronę po każdym punkcie. Po meczu `R` rozpoczyna nowy.

## Struktura projektu

- `main.py` — okno Panda3D, menu, wejście z klawiatury i połączenie pętli gry z kamerami.
- `game/scene.py` — kort, linie, siatka, postacie, wirtualne rakiety i piłka 3D.
- `game/match.py` — fizyka, ruch wspomagany, AI, serwis i kontakt po zamachu.
- `vision/tracker.py` — wątki OpenCV/MediaPipe Pose + Hands, filtr One Euro, śledzenie maksymalnie dwóch osób i wykrywanie zamachu.
- `rules/tennis.py` — punktacja gemów, setów i tie-breaków.
- `config/settings.py` — bezpieczny odczyt i zapis ustawień w `%APPDATA%\AI Tennis\settings.json`.
- `ui/hud.py` — formatowanie wyniku i statusu śledzenia.
- `requirements.txt` — przypięte wersje bibliotek.

## Wymagania i ograniczenia

Potrzebna jest kamera USB lub wbudowana, 64-bitowy Windows i działający sterownik grafiki 3D. Śledzenie działa na procesorze, więc płynność zależy od szybkości CPU i jakości kamery; gra zmniejsza obraz wejściowy do 640×480. Przy jednej kamerze kadr jest dzielony na lewą i prawą połowę, co daje stabilne przypisanie graczy, ale obie osoby powinny pozostać po swoich stronach kadru. Przy słabym świetle lub zasłoniętym nadgarstku wykrywanie zamachów może być mniej pewne.
