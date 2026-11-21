package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const (
	bokA = "ec21bf8d-eeac-445d-ad6f-0ba9168d3359"
	bokB = "a9d7877a-6e8b-4746-bbd7-1cd36d90b07b"
)

func TestRamHarTypOchLangd(t *testing.T) {
	got := ram{typBok, []byte("abc")}.bytes()
	want := []byte{typBok, 3, 0, 'a', 'b', 'c'}
	if !bytes.Equal(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestBokvaktFoljerOppnaOchStang(t *testing.T) {
	var b Bokvakt
	b.Rad("Opening document in unlocked mode: " + bokA)
	if b.Oppen() != bokA {
		t.Fatalf("oppen = %q", b.Oppen())
	}
	b.Rad("worker on " + bokA + " now exiting")
	if b.Oppen() != "" {
		t.Fatalf("stangd bok syns: %q", b.Oppen())
	}
}

func TestBokvaktDoljerBokBakomLasskarmen(t *testing.T) {
	var b Bokvakt
	b.Rad("Opening document in unlocked mode: " + bokA)
	b.Rad("lock changed: true")
	if b.Oppen() != "" {
		t.Fatalf("last platta visar %q", b.Oppen())
	}
	b.Rad("lock changed: false")
	if b.Oppen() != bokA {
		t.Fatalf("upplast platta visar %q", b.Oppen())
	}
}

func TestBokvaktIgnorerarAnnanBoksStangning(t *testing.T) {
	var b Bokvakt
	b.Rad("Opening document in unlocked mode: " + bokA)
	b.Rad("worker on " + bokB + " now exiting")
	if b.Oppen() != bokA {
		t.Fatalf("oppen = %q", b.Oppen())
	}
}

func post(ms int64, typ, kod uint16, varde int32) []byte {
	ut := new(bytes.Buffer)
	binary.Write(ut, binary.LittleEndian, ms/1000)
	binary.Write(ut, binary.LittleEndian, (ms%1000)*1000)
	binary.Write(ut, binary.LittleEndian, typ)
	binary.Write(ut, binary.LittleEndian, kod)
	binary.Write(ut, binary.LittleEndian, varde)
	return ut.Bytes()
}

func draget(start, slut int64, x, y int32) []byte {
	return bytes.Join([][]byte{
		post(start-5, evAbs, absX, x), post(start-5, evAbs, absY, y),
		post(start, evKey, btnBeroring, 1),
		post(start+5, evAbs, absX, x+10),
		post(slut, evKey, btnBeroring, 0),
	}, nil)
}

func TestPosternaAr24Byte(t *testing.T) {
	if len(post(1, evKey, btnBeroring, 1)) != storlekPost {
		t.Fatal("fel storlek")
	}
}

func TestSamlareGerTiderOchForstaPunkt(t *testing.T) {
	var s Samlare
	var klara []Drag
	for _, h := range lasPoster(draget(1000, 1400, 500, 600)) {
		if d := s.Mata(h); d != nil {
			klara = append(klara, *d)
		}
	}
	if len(klara) != 1 {
		t.Fatalf("drag = %d", len(klara))
	}
	d := klara[0]
	if d.T0 != 1000 || d.T1 != 1400 || d.X != 500 || d.Y != 600 {
		t.Fatalf("drag = %+v", d)
	}
}

func TestLaspostHoppaOverKlippt(t *testing.T) {
	if n := len(lasPoster(post(1, evKey, btnBeroring, 1)[:10])); n != 0 {
		t.Fatalf("poster = %d", n)
	}
}

func TestPennloggSkriverBaraTillatenBok(t *testing.T) {
	mapp := t.TempDir()
	logg := &Pennlogg{Mapp: mapp, Tillatna: map[string]bool{bokA: true}, Tak: 1024}
	logg.Drag(Drag{T0: 1, T1: 2}, bokA, bokA)
	logg.Drag(Drag{T0: 3, T1: 4}, bokB, bokB)
	logg.Drag(Drag{T0: 5, T1: 6}, "", "")
	rader, _ := os.ReadFile(filepath.Join(mapp, bokA+".jsonl"))
	var d Drag
	if err := json.Unmarshal(bytes.TrimSpace(rader), &d); err != nil || d.T0 != 1 {
		t.Fatalf("logg = %q (%v)", rader, err)
	}
	if _, err := os.Stat(filepath.Join(mapp, bokB+".jsonl")); err == nil {
		t.Fatal("spärrad bok loggades")
	}
}

func TestPennloggStopparDragSomBytteBok(t *testing.T) {
	mapp := t.TempDir()
	logg := &Pennlogg{Mapp: mapp, Tillatna: map[string]bool{bokA: true}, Tak: 1024}
	logg.Drag(Drag{T0: 1, T1: 2}, bokA, bokB)
	if _, err := os.Stat(filepath.Join(mapp, bokA+".jsonl")); err == nil {
		t.Fatal("drag som lämnade boken loggades")
	}
}

func TestPennloggHarTak(t *testing.T) {
	mapp := t.TempDir()
	logg := &Pennlogg{Mapp: mapp, Tillatna: map[string]bool{bokA: true}, Tak: 60}
	for n := 0; n < 20; n++ {
		logg.Drag(Drag{T0: 1, T1: 2}, bokA, bokA)
	}
	info, err := os.Stat(filepath.Join(mapp, bokA+".jsonl"))
	if err != nil || info.Size() > 60 {
		t.Fatalf("storlek %v (%v)", info, err)
	}
}

func TestPumpenSkickarBlockSomRamar(t *testing.T) {
	ramar := make(chan ram, 4)
	pump(strings.NewReader("hej"), typPenna, ramar)
	r := <-ramar
	if r.typ != typPenna || string(r.data) != "hej" {
		t.Fatalf("ram = %+v", r)
	}
}

func TestSkrivfelAvslutar(t *testing.T) {
	ingen := filepath.Join(t.TempDir(), "ingen")
	err := lyssna(trasig{}, nil, ingen, func() string { return "" }, time.Millisecond, 5*time.Second)
	if err == nil {
		t.Fatal("skrivfel gav inget fel")
	}
}

func TestStangdEnhetAvslutar(t *testing.T) {
	ingen := filepath.Join(t.TempDir(), "ingen")
	kallor := map[byte]io.Reader{typPenna: strings.NewReader("")}
	err := lyssna(io.Discard, kallor, ingen, func() string { return "" }, time.Second, 5*time.Second)
	if err == nil || !strings.Contains(err.Error(), "stängdes") {
		t.Fatalf("err = %v", err)
	}
}

type trasig struct{}

func (trasig) Write([]byte) (int, error) { return 0, os.ErrClosed }

func TestLasTillatnaHoppaOverOgiltigaRader(t *testing.T) {
	got := lasTillatna(strings.NewReader(bokA + "\n../../etc/passwd\n\n"))
	if len(got) != 1 || !got[bokA] {
		t.Fatalf("tillåtna = %v", got)
	}
}

func TestVakenlaseRadHarUtgang(t *testing.T) {
	if rad := vakenRad(); !strings.HasPrefix(rad, "ab13 ") || len(strings.Fields(rad)) != 2 {
		t.Fatalf("rad = %q", rad)
	}
}

func TestKnappenTasEnGang(t *testing.T) {
	fil := filepath.Join(t.TempDir(), "ab13-fraga")
	if knappTryckt(fil) {
		t.Fatal("ingen fil gav tryck")
	}
	if err := os.WriteFile(fil, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if !knappTryckt(fil) || knappTryckt(fil) {
		t.Fatal("trycket ska räknas en gång")
	}
}

func TestKnappfilenLiggerITmpfs(t *testing.T) {
	if !strings.HasPrefix(knappfil, "/run/") || typKnapp != 4 {
		t.Fatalf("knappfil %q, typ %d", knappfil, typKnapp)
	}
}

// Lyssningsslingan, inte bara hjälpfunktionen: utan anropet i slingan når trycket aldrig datorn.
func TestLyssnaSkickarKnappenEnGang(t *testing.T) {
	fil := filepath.Join(t.TempDir(), "ab13-fraga")
	if err := os.WriteFile(fil, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	penna, _ := io.Pipe()
	beroring, _ := io.Pipe()
	var ut bytes.Buffer
	kallor := map[byte]io.Reader{typPenna: penna, typBeroring: beroring}
	err := lyssna(&ut, kallor, fil, func() string { return bokA }, 10*time.Millisecond, 300*time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	knappar, bocker := 0, 0
	for data := ut.Bytes(); len(data) >= 3; {
		langd := int(binary.LittleEndian.Uint16(data[1:3]))
		switch data[0] {
		case typKnapp:
			knappar++
		case typBok:
			bocker++
		}
		data = data[3+langd:]
	}
	if knappar != 1 || bocker == 0 {
		t.Fatalf("knappramar %d, bokramar %d", knappar, bocker)
	}
	if _, err := os.Stat(fil); !os.IsNotExist(err) {
		t.Fatal("knappfilen ska vara borttagen")
	}
}

func sysTrad(t *testing.T, namn map[string]string) string {
	t.Helper()
	rot := t.TempDir()
	for enhet, text := range namn {
		mapp := filepath.Join(rot, enhet, "device")
		if err := os.MkdirAll(mapp, 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(mapp, "name"), []byte(text+"\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return rot
}

func TestEnheternaHittasEfterNamnPaPlattan(t *testing.T) {
	rot := sysTrad(t, map[string]string{"event1": "hall", "event2": "Elan marker input", "event3": "Elan touch input"})
	penna, beroring := hittaEnheter(rot)
	if penna != "/dev/input/event2" || beroring != "/dev/input/event3" {
		t.Fatalf("penna %q, beröring %q", penna, beroring)
	}
}

// Emulatorn numrerar annorlunda: pennan är event1 och beröringen event2.
func TestEnheternaHittasEfterNamnIEmulatorn(t *testing.T) {
	rot := sysTrad(t, map[string]string{"event0": "pwrkey", "event1": "Elan marker input", "event2": "Elan touchscreen"})
	penna, beroring := hittaEnheter(rot)
	if penna != "/dev/input/event1" || beroring != "/dev/input/event2" {
		t.Fatalf("penna %q, beröring %q", penna, beroring)
	}
}

func TestOkandaNamnGerPlattansEnheter(t *testing.T) {
	penna, beroring := hittaEnheter(filepath.Join(t.TempDir(), "saknas"))
	if penna != enhetPenna || beroring != enhetBeroring {
		t.Fatalf("penna %q, beröring %q", penna, beroring)
	}
}

func TestVersionsradenVisarNamnsokningen(t *testing.T) {
	if got := versionsrad(); got != "ab13 4" {
		t.Fatalf("versionsrad() = %q, vill ha \"ab13 4\"", got)
	}
}

// Pennlåset får aldrig bli kvar: tystnar pennan släpper demonen den genom att avsluta.
func TestVilaAvslutarNarPennanTystnat(t *testing.T) {
	ingen := filepath.Join(t.TempDir(), "ingen")
	penna, _ := io.Pipe()
	kallor := map[byte]io.Reader{typPenna: penna}
	start := time.Now()
	err := lyssnaMedVila(io.Discard, kallor, ingen, func() string { return "" }, 10*time.Millisecond, 5*time.Second,
		80*time.Millisecond)
	if err != nil || time.Since(start) > 2*time.Second {
		t.Fatalf("err = %v efter %v", err, time.Since(start))
	}
}

func TestPennanHallerLasetVidLiv(t *testing.T) {
	ingen := filepath.Join(t.TempDir(), "ingen")
	las, skriv := io.Pipe()
	go func() {
		for i := 0; i < 20; i++ {
			skriv.Write([]byte("x"))
			time.Sleep(20 * time.Millisecond)
		}
	}()
	start := time.Now()
	lyssnaMedVila(io.Discard, map[byte]io.Reader{typPenna: las}, ingen, func() string { return "" },
		10*time.Millisecond, 5*time.Second, 150*time.Millisecond)
	if time.Since(start) < 400*time.Millisecond {
		t.Fatalf("avslutade efter %v trots att pennan rörde sig", time.Since(start))
	}
}

func TestGrabArEvdevsIoctl(t *testing.T) {
	if eviocgrab != 0x40044590 {
		t.Fatalf("eviocgrab = %#x", eviocgrab)
	}
}

// Loggen följs i en ström. Att läsa om 2000 rader varannan sekund kostade 9 % av en kärna (mätt 21/11).
func TestFoljarenLaserRaderSomDeKommer(t *testing.T) {
	las, skriv := io.Pipe()
	f := &Bokfoljare{}
	go f.folj(las)
	fmt.Fprintln(skriv, "Opening document in unlocked mode: "+bokA)
	vantaPa(t, func() bool { return f.Oppen() == bokA })
	fmt.Fprintln(skriv, "worker on "+bokA+" now exiting")
	vantaPa(t, func() bool { return f.Oppen() == "" })
}

func TestFoljarenBorjarOmNarAppenStartatOm(t *testing.T) {
	startade := []string{}
	pid := "100"
	f := &Bokfoljare{
		pid: func() string { return pid },
		starta: func(p string) (io.ReadCloser, func()) {
			startade = append(startade, p)
			return io.NopCloser(strings.NewReader("Opening document in unlocked mode: " + bokA + "\n")), func() {}
		},
	}
	f.Koll()
	vantaPa(t, func() bool { return f.Oppen() == bokA })
	f.Koll()
	pid = "200"
	f.Koll()
	if len(startade) != 2 || startade[1] != "200" {
		t.Fatalf("startade = %v", startade)
	}
}

func TestFoljarenUtanAppVisarIngenBok(t *testing.T) {
	f := &Bokfoljare{pid: func() string { return "" }, starta: func(string) (io.ReadCloser, func()) {
		t.Fatal("ingen app, ingen logg att följa")
		return nil, nil
	}}
	if f.Koll() != "" {
		t.Fatal("bok utan app")
	}
}

func TestPidHittasIProcUtanNyProcess(t *testing.T) {
	rot := t.TempDir()
	for pid, namn := range map[string]string{"12": "systemd", "345": "xochitl", "x": "xochitl"} {
		os.MkdirAll(filepath.Join(rot, pid), 0o755)
		os.WriteFile(filepath.Join(rot, pid, "comm"), []byte(namn+"\n"), 0o644)
	}
	if got := pidAv(rot, "xochitl"); got != "345" {
		t.Fatalf("pidAv = %q", got)
	}
}

func vantaPa(t *testing.T, klar func() bool) {
	t.Helper()
	for i := 0; i < 200; i++ {
		if klar() {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatal("villkoret blev aldrig sant")
}
