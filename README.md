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

Gra używa modelu MediaPipe Pose dostarczanego w kole pakietu (`model_complexity=1`), więc nie pobiera żadnych plików modeli. Po instalacji zależności gra nie używa internetu. Obraz kamery ani dane ciała nie opuszczają komputera i nie są zapisywane na dysku.

## Pierwsza konfiguracja kamery

1. W menu wybierz tryb i poziom trudności.
2. Kliknij **Odśwież listę kamer**, aby sprawdzić urządzenia 0–7. Wybierz numer kamery dla gracza 1; w lokalnym multiplayerze wskaż też kamerę gracza 2.
3. Wybierz **jedna kamera · lewa / prawa**, jeśli jedna kamera widzi obie osoby: lewa połowa podglądu to gracz 1, prawa — gracz 2. Przy dwóch kamerach wybierz **osobna kamera dla gracza 2**; każdy podgląd pokazuje wtedy obraz własnej kamery, a pod podglądami widać przypisanie „gracz 1 → kamera X, gracz 2 → kamera Y”.
4. Po wykryciu kamery gra uruchamia lokalny podgląd i śledzenie. Na obrazie każdej kamery rysowany jest szkielet: barki, biodra, kolana, łokcie, nadgarstki i głowa. Ręka dominująca jest cytrynowa, a kolor punktów barku, łokcia i nadgarstka pokazuje pewność detekcji (zielony — dobra, pomarańczowy — słaba, czerwony — zbyt słaba). Pasek u góry podglądu pokazuje fazę zamachu.
5. **Lustro** odwraca podgląd jak w lusterku (zalecane). **Obrót 180°** włącz tylko wtedy, gdy kamera jest zamontowana do góry nogami — sylwetka w podglądzie musi stać głową do góry. Starsze ustawienia z domyślnym obrotem są automatycznie migrowane.
6. Kalibracja jest opcjonalna, ale poprawia ustawienie bazowe. Stań niemal cały w kadrze, przyjmij pozycję gotowości, a następnie wykonaj po kolei forehand, backhand i serwis zgodnie z komunikatami. Każdy gracz kalibruje się osobno.
7. Kliknij **Rozpocznij**. Kamera pracuje w osobnym wątku; gra korzysta z najnowszej klatki, więc nie odtwarza opóźnionej kolejki.

Podgląd można zatrzymać w menu. Jeśli kamera lub biblioteka śledząca jest niedostępna, menu pokaże powód, a mecz nadal można rozegrać klawiaturą.

## Sterowanie ruchem

Stań około 1,5–2,5 m od kamery, przodem do niej. W podglądzie muszą być widoczne głowa, barki, biodra oraz łokieć i nadgarstek ręki dominującej.

Każde uderzenie składa się z trzech faz i zostaje zaliczone dopiero po wszystkich:

1. **Przygotowanie** — ręka w strefie uderzenia (forehand: po swojej stronie, backhand: po drugiej stronie tułowia, serwis: wysoko nad głową) z widocznym barkiem, łokciem i nadgarstkiem.
2. **Utrzymanie** — około 0,2 s prawie bez ruchu. Podgląd pokazuje „TRZYMAJ”, a potem „GOTOWY · UDERZ!”. Postać na korcie przyjmuje wtedy tę samą pozycję. Pozycję można trzymać dłużej i czekać na piłkę.
3. **Zamach** — jeden zdecydowany, szybki ruch w kierunku uderzenia, w którym przesuwa się także łokieć (całe przedramię): forehand przez tułów na drugą stronę, backhand w stronę ręki dominującej, serwis w dół i do przodu.

Odrzucane są: machanie samą dłonią lub nadgarstkiem, ruch tam i z powrotem, przechylanie tułowia, drżenie obrazu, zamach bez przygotowania, zbyt krótki lub zbyt wolny ruch oraz klatki, w których kamera słabo widzi ramię. Pod podglądem pojawia się wtedy krótka przyczyna, np. „RUSZ CAŁYM PRZEDRAMIENIEM”.

- **Ustawienie zawodnika:** przechyl lub przesuń tułów w lewo albo prawo (opcja **RUCH** w menu). W meczu z AI i treningu postać pomaga dobiec do piłki; w trybie dwóch graczy pomaga znacznie mniej, więc trzeba się ustawić własnym ruchem. Pierścień na korcie pokazuje, gdzie piłkę najlepiej przyjąć.
- **Serwis:** gdy serwujesz, wykonaj gest serwisu. Forehand lub backhand nie rozpoczyna serwisu przez pierwsze 5 sekund; później gra przyjmuje też inny rozpoznany zamach, żeby nie zablokować meczu.
- **Odbicie:** rakieta trafia piłkę, jeśli w ciągu ok. 0,3 s od rozpoznanego zamachu piłka znajdzie się w zasięgu postaci. Moment kontaktu steruje kierunkiem: wcześniej — po krosie, później — wzdłuż linii. Słaby kontakt może skończyć się autem lub siatką. Komunikat w lewym dolnym rogu podpowiada przyczynę pudła (za wcześnie, za późno, za daleko).
- Ustawienie lewej lub prawej ręki wpływa na interpretację forehandu i backhandu. `H` przełącza rękę gracza 1; `Shift+H` gracza 2 (bez restartu kamery).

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
- **Samouczek:** sześć ćwiczeń zaliczanych wyłącznie na podstawie sygnałów z kamery: ustawienie w kadrze (widoczne barki, biodra, łokieć i nadgarstek), ruch tułowiem w obie strony, przygotowanie ręki z utrzymaniem pozycji oraz po dwa poprawnie rozpoznane forehandy, backhandy i serwisy. Klawiatura nie zalicza ćwiczeń. Podczas lekcji piłki nie są podawane; po ukończeniu zaczyna się swobodny trening.

Wymiany toczą się na korcie singlowym o rzeczywistych wymiarach (linie boczne singla, pola serwisowe 6,40 m od siatki). Gra liczy punkty `0–15–30–40`, równowagę i przewagę, gemy z przewagą dwóch punktów, sety do sześciu gemów z różnicą dwóch lub tie-break przy `6:6`, a mecz do dwóch wygranych setów. Serwujący zmienia się po gemie, a pola serwisowe zmieniają stronę po każdym punkcie. Po meczu `R` rozpoczyna nowy.

## Struktura projektu

- `main.py` — okno Panda3D, menu, HUD, samouczek, wejście z klawiatury i połączenie pętli gry z kamerami.
- `game/scene.py` — kort, linie, siatka, trybuny, zawodnicy z animacją biegu i zamachów, rakiety, piłka z cieniem i śladem.
- `game/meshes.py` — proceduralne bryły (kończyny, elipsoidy, rama rakiety) i tekstury generowane w kodzie (siatka, naciąg, cień).
- `game/match.py` — fizyka, ruch wspomagany, AI, serwis, okno kontaktu rakiety z piłką.
- `vision/tracker.py` — wątki OpenCV/MediaPipe Pose, filtr One Euro, przypisanie kamer i graczy, rysowanie szkieletu.
- `vision/gestures.py` — rozpoznawanie forehandu, backhandu i serwisu (przygotowanie → utrzymanie → zamach).
- `rules/tennis.py` — punktacja gemów, setów i tie-breaków.
- `config/settings.py` — bezpieczny odczyt i zapis ustawień w `%APPDATA%\AI Tennis\settings.json`.
- `ui/hud.py` — teksty wyniku, statusu kamery i faz zamachu.
- `tests/` — testy detektora zamachów (syntetyczne sylwetki, 10 i 30 kl./s) i logiki meczu.
- `tools/visual_check.py` — automatyczny przegląd ekranów na sztucznych kamerach (bez prawdziwego obrazu).
- `requirements.txt` — przypięte wersje bibliotek.

## Testy i przegląd ekranów

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe tools\visual_check.py output\visual-check
```

Drugie polecenie przechodzi przez menu, ustawienia kamer (jedna, dwie i wspólna kamera), kalibrację, mecz z AI, trening, samouczek i tryb dwóch graczy, zapisując zrzuty ekranu do `output\visual-check`. Używa rysowanych sylwetek zamiast kamery.

## Wymagania i ograniczenia

Potrzebna jest kamera USB lub wbudowana, 64-bitowy Windows i działający sterownik grafiki 3D. Śledzenie działa na procesorze, więc płynność zależy od szybkości CPU i kamery; gra zmniejsza obraz wejściowy do 640×480. Część kamer laptopowych przy słabym świetle daje tylko około 10 klatek na sekundę — rozpoznawanie zamachów jest na to przygotowane, ale więcej światła daje szybszą i pewniejszą reakcję. Przy jednej kamerze kadr jest dzielony na lewą i prawą połowę, co daje stabilne przypisanie graczy, ale obie osoby powinny pozostać po swoich stronach kadru. Przy słabym świetle lub zasłoniętym łokciu albo nadgarstku zamach nie zostanie zaliczony — podgląd pokaże wtedy „POKAŻ CAŁE RAMIĘ”.
