# Dwa tunele WireGuard dla maszyn wirtualnych

[README](../README.md) · [Zgodność systemów](platforms.md) · [Instalacja](install.md) · [Mapa plików](files.md) · [Testy](../tests/README.md)

Projekt wysyła ruch wybranych maszyn wirtualnych do internetu przez Twój serwer VPS i odcina je od sieci, gdy tunel przestanie działać. W samej maszynie nie instalujesz VPN-a, więc nie da się go wyłączyć z jej wnętrza.

Maszyna gościa pobiera adres przez DHCP. Brama kieruje ruch do pierwszego tunelu. Pośrednik odszyfrowuje pakiety i wysyła je drugim tunelem do serwera VPS. Serwer zastępuje adres źródłowy swoim publicznym IPv4. Gdy zabraknie któregoś tunelu, trasa awaryjna blokuje wyjście gościa przez domowy router.

## Czego potrzebujesz

| Rola | Na czym działa | Co instalujesz |
|---|---|---|
| Komputer do zarządzania | Windows, Linux lub macOS | Klient OpenSSH. Tailscale jest opcjonalny, jeśli masz prywatne połączenie z bramą. |
| Gość | Linux, np. Kali, Ubuntu lub Fedora | Wystarczy DHCP. Opcjonalny skrypt testowy wymaga Linuksa. |
| Brama `gateway` | VM z Linuksem i dwiema kartami albo host z prywatnym mostem, np. Proxmox | DHCP, zapora, reguły routingu i pierwszy tunel |
| Pośrednik `relay` | Osobna VM z Linuksem, minikomputer lub Raspberry Pi | Oba tunele, zapora i przekazywanie pakietów |
| Serwer `vps` | Linux ze stałym publicznym IPv4 na interfejsie | Drugi tunel, routing i translacja adresu źródłowego (SNAT) |

Gość z Windows lub macOS powinien móc korzystać z DHCP. Dla tych systemów są [ręczne testy](platforms.md#manual-guest-checks). Nie potwierdziliśmy ich na sprzęcie. Brama, pośrednik i VPS wymagają Linuksa z systemd. Instrukcja instalacji dotyczy Debiana 12 lub nowszego i Ubuntu 22.04 lub nowszego. Inne dystrybucje mogą wymagać dostosowania.

## Wariant bez Proxmoxa i Raspberry Pi

Na jednym komputerze z wirtualizacją możesz uruchomić trzy osobne VM. VPS pozostaje osobnym serwerem.

1. Przygotuj prywatny przełącznik bez NAT, DHCP, adresu hosta i wyjścia do LAN.
2. Pierwszą kartę bramy podłącz do sieci LAN, a drugą do tego przełącznika. Na drugiej ustaw `10.86.10.1/24` bez bramy domyślnej. W `GUEST_NIC` wpisz jej nazwę, np. `ens19`.
3. Pośrednika podłącz do tego samego LAN co pierwsza karta bramy. W `RELAY_NIC` wpisz nazwę jego interfejsu LAN.
4. Gość ma mieć tylko jedną kartę na prywatnym przełączniku. Podłącz ją dopiero po uruchomieniu zabezpieczeń.

Szczegóły obu wariantów znajdziesz w [opisie sieci](platforms.md#gateway-layouts). Wszystkie adresy są przykładowe. Podsieci projektu ustawiasz w `site.json`. Zmień je, jeśli pokrywają się z sieciami, których już używasz.

## Jak zacząć

Na Linuksie z Git, Bash i Pythonem 3.10+ możesz sprawdzić projekt bez uprawnień administratora. Po pobraniu repozytorium testy lokalne działają bez sieci.

```bash
git clone https://github.com/uhyverher/wireguard-homelab.git
cd wireguard-homelab
python3 -m unittest discover -s tests -v
python3 scripts/stage.py --help
```

1. Zapewnij sobie dostęp do konsoli i zrób kopię ustawień. Przeczytaj [ograniczenia](../SECURITY.md). Brama i pośrednik zmieniają globalne przekazywanie IPv4.
2. Na każdej z trzech maszyn sieciowych przygotuj tę samą prywatną kopię [site.json.example](../configs/site.json.example). Klucze utwórz oddzielnie. Wymień wyłącznie klucze publiczne.
3. Postępuj według [instrukcji instalacji](install.md). Sprawdź wygenerowane pliki przed skopiowaniem.
4. Uruchom kolejno VPS, pośrednika i bramę. Podłącz jednego gościa testowego. Sprawdź jego adres, trasy i publiczny IPv4. Logowanie przez `ssh lab-guest` jest opcjonalne.
5. Wykonaj [próby kontrolne](../tests/network-audit.md) w oknie serwisowym. Wyłączenie tunelu przerywa ruch wszystkich gości na tej trasie. Wynik `INCONCLUSIVE` oznacza, że trzeba powtórzyć pomiar.

Na działającym wdrożeniu pomiń instalator. Zobacz [diagnostykę](operations.md) i [komendy do usunięcia projektu](operations.md#remove-the-project). Siedem opisanych prób dotyczy pierwotnego sprzętu. CI odtwarza ścieżkę sieciową w Linuksie w obu wariantach. Pełną instalację sprawdzono w [laboratorium na kontenerach](../tests/README.md#install-lab). Instalacja od zera na niezależnym sprzęcie pozostaje do sprawdzenia.
