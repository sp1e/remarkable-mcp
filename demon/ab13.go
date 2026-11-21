// ab13 körs på platten. Den läser pennan, beröringen och appens logg och skriver aldrig till en indataenhet.
// Med --grab tar den pennan och beröringen ensam, så att plattans app inte ritar medan datorn målar.
//
// lyssna: en enda uppkoppling till datorn. Ett skrivfel avslutar programmet, så att inget blir kvar när ssh försvinner.
// pennlogg: dragens riktiga tider, bara i tillåtna dokument. Allt som inte bevisligen är tillåtet loggas inte.
package main

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

const (
	typPenna    byte = 1
	typBeroring byte = 2
	typBok      byte = 3
	typKnapp    byte = 4

	enhetPenna    = "/dev/input/event2"
	enhetBeroring = "/dev/input/event3"
	vakenlas      = "/sys/power/wake_lock"
	knappfil      = "/run/ab13-fraga" // Knappen "Fråga Claude" skapar filen; tmpfs, borta vid omstart.
	sysInput      = "/sys/class/input"
	namnPenna     = "Elan marker input"
	namnBeroring  = "Elan touch" // "Elan touch input" på plattan, "Elan touchscreen" i emulatorn.

	storlekPost  = 24
	evKey        = 1
	evAbs        = 3
	absX         = 0
	absY         = 1
	btnBeroring  = 330
	blockStorlek = 4096
	loggrader    = "2000"
	maxLoggfil   = 8 * 1024 * 1024
	bevaka       = 2 * time.Second
	lasetsTid    = 60 * time.Second
	fornya       = 30 * time.Second
	standardTak  = 8 * 3600
	standardVila = 600 // Sekunder utan penna innan ett pennlås släpps.
	eviocgrab    = 0x40044590
)

const uuid = `[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}`

var (
	ettId    = regexp.MustCompile(`^` + uuid + `$`)
	handelse = regexp.MustCompile(`Opening document in unlocked mode: (` + uuid + `)|worker on (` + uuid +
		`) now exiting|lock changed: (true|false)`)
)

type ram struct {
	typ  byte
	data []byte
}

func (r ram) bytes() []byte {
	ut := make([]byte, 3, 3+len(r.data))
	ut[0] = r.typ
	binary.LittleEndian.PutUint16(ut[1:], uint16(len(r.data)))
	return append(ut, r.data...)
}

// Bokvakt läser appens logg på samma sätt som oppet_dokument i platta.py.
type Bokvakt struct {
	oppen string
	last  bool
}

func (b *Bokvakt) Rad(rad string) {
	for _, t := range handelse.FindAllStringSubmatch(rad, -1) {
		switch {
		case t[1] != "":
			b.oppen = t[1]
		case t[3] != "":
			b.last = t[3] == "true"
		case t[2] == b.oppen:
			b.oppen = ""
		}
	}
}

func (b *Bokvakt) Oppen() string {
	if b.last {
		return ""
	}
	return b.oppen
}

// lasBok ger tom sträng när boken inte går att avgöra. Tom betyder fel bok för både Riddle och pennloggen.
func lasBok() string {
	return foljaren.Koll()
}

var foljaren = &Bokfoljare{pid: func() string { return pidAv("/proc", "xochitl") }, starta: foljJournalen}

// Bokfoljare följer appens logg i en ström och håller reda på öppen bok. Loggen läses en gång och sedan rad
// för rad, så att demonen inte kostar plattan något när ingenting händer.
type Bokfoljare struct {
	mu     sync.Mutex
	vakt   Bokvakt
	foljd  string
	stang  func()
	pid    func() string
	starta func(pid string) (io.ReadCloser, func())
}

func (f *Bokfoljare) folj(r io.Reader) {
	rader := bufio.NewScanner(r)
	rader.Buffer(make([]byte, 64*1024), 1024*1024)
	for rader.Scan() {
		f.mu.Lock()
		f.vakt.Rad(rader.Text())
		f.mu.Unlock()
	}
}

func (f *Bokfoljare) Oppen() string {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.vakt.Oppen()
}

// Koll byter logg när appen har startat om och svarar med öppen bok. Utan app finns ingen öppen bok.
func (f *Bokfoljare) Koll() string {
	pid := f.pid()
	if pid != f.foljd {
		if f.stang != nil {
			f.stang()
		}
		f.mu.Lock()
		f.vakt, f.foljd, f.stang = Bokvakt{}, pid, nil
		f.mu.Unlock()
		if pid != "" {
			logg, stang := f.starta(pid)
			f.stang = stang
			go f.folj(logg)
		}
	}
	if pid == "" {
		return ""
	}
	return f.Oppen()
}

// pidAv läser /proc i stället för att starta pidof varannan sekund.
func pidAv(proc, namn string) string {
	mappar, _ := filepath.Glob(filepath.Join(proc, "[0-9]*"))
	for _, mapp := range mappar {
		if comm, err := os.ReadFile(filepath.Join(mapp, "comm")); err == nil && strings.TrimSpace(string(comm)) == namn {
			return filepath.Base(mapp)
		}
	}
	return ""
}

func foljJournalen(pid string) (io.ReadCloser, func()) {
	kommando := exec.Command("journalctl", "-b", "_PID="+pid, "-o", "cat", "--no-pager", "-n", loggrader, "-f")
	ut, err := kommando.StdoutPipe()
	if err != nil || kommando.Start() != nil {
		return io.NopCloser(strings.NewReader("")), func() {}
	}
	return ut, func() {
		kommando.Process.Kill()
		kommando.Wait()
	}
}

// Post är en input_event på aarch64.
type Post struct {
	Sek, Usek int64
	Typ, Kod  uint16
	Varde     int32
}

func lasPoster(block []byte) []Post {
	ut := make([]Post, 0, len(block)/storlekPost)
	for ; len(block) >= storlekPost; block = block[storlekPost:] {
		ut = append(ut, Post{
			Sek:   int64(binary.LittleEndian.Uint64(block)),
			Usek:  int64(binary.LittleEndian.Uint64(block[8:])),
			Typ:   binary.LittleEndian.Uint16(block[16:]),
			Kod:   binary.LittleEndian.Uint16(block[18:]),
			Varde: int32(binary.LittleEndian.Uint32(block[20:])),
		})
	}
	return ut
}

// Drag är ett streck från nedslag till lyft, i pennans koordinater.
type Drag struct {
	T0 int64 `json:"t0"`
	T1 int64 `json:"t1"`
	X  int32 `json:"x"`
	Y  int32 `json:"y"`
	N  int   `json:"n"`
}

// Samlare gör poster till drag. Läget kommer före nedslaget, så det sparas också när pennan är i luften.
type Samlare struct {
	x, y     int32
	pagaende *Drag
}

func (s *Samlare) Mata(p Post) *Drag {
	ms := p.Sek*1000 + p.Usek/1000
	switch {
	case p.Typ == evAbs && (p.Kod == absX || p.Kod == absY):
		if p.Kod == absX {
			s.x = p.Varde
		} else {
			s.y = p.Varde
		}
		if s.pagaende != nil {
			s.pagaende.N++
		}
	case p.Typ == evKey && p.Kod == btnBeroring && p.Varde == 1:
		s.pagaende = &Drag{T0: ms, X: s.x, Y: s.y}
	case p.Typ == evKey && p.Kod == btnBeroring && s.pagaende != nil:
		klart := s.pagaende
		klart.T1 = ms
		s.pagaende = nil
		return klart
	}
	return nil
}

// Pennlogg skriver ett drag bara när samma tillåtna bok var öppen både före och efter.
type Pennlogg struct {
	Mapp     string
	Tillatna map[string]bool
	Tak      int64
}

func (p *Pennlogg) Drag(d Drag, fore, efter string) {
	if fore != efter || !p.Tillatna[fore] || !ettId.MatchString(fore) {
		return
	}
	rad, err := json.Marshal(d)
	if err != nil {
		return
	}
	namn := filepath.Join(p.Mapp, fore+".jsonl")
	if info, err := os.Stat(namn); err == nil && info.Size()+int64(len(rad))+1 > p.Tak {
		return
	}
	if int64(len(rad))+1 > p.Tak {
		return
	}
	fil, err := os.OpenFile(namn, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		fmt.Fprintln(os.Stderr, "pennlogg:", err)
		return
	}
	defer fil.Close()
	if _, err := fil.Write(append(rad, '\n')); err != nil {
		fmt.Fprintln(os.Stderr, "pennlogg:", err)
	}
}

func lasTillatna(r io.Reader) map[string]bool {
	ut := map[string]bool{}
	rader := bufio.NewScanner(r)
	for rader.Scan() {
		if rad := strings.TrimSpace(rader.Text()); ettId.MatchString(rad) {
			ut[rad] = true
		}
	}
	return ut
}

func pump(r io.Reader, typ byte, ramar chan<- ram) {
	for {
		block := make([]byte, blockStorlek)
		n, err := r.Read(block)
		if n > 0 {
			ramar <- ram{typ, block[:n]}
		}
		if err != nil {
			return
		}
	}
}

func vakenRad() string {
	return fmt.Sprintf("ab13 %d", lasetsTid.Nanoseconds())
}

// hallVaken förnyar ett lås som går ut av sig självt, så att en död demon aldrig håller platten vaken.
func hallVaken() {
	for {
		if err := os.WriteFile(vakenlas, []byte(vakenRad()), 0o200); err != nil {
			fmt.Fprintln(os.Stderr, "vaken:", err)
			return
		}
		time.Sleep(fornya)
	}
}

// knappTryckt tar bort filen, så att ett tryck räknas en gång.
func knappTryckt(fil string) bool {
	return os.Remove(fil) == nil
}

func korLyssna(argument []string) error {
	val := flag.NewFlagSet("lyssna", flag.ExitOnError)
	tak := val.Int("tak-s", standardTak, "avslutar efter så många sekunder")
	vaken := val.Bool("vaken", false, "håller platten vaken under sessionen")
	grab := val.Bool("grab", false, "tar pennan och beröringen ensam; plattans app ser dem inte")
	vila := val.Int("vila-s", standardVila, "med --grab: avslutar när pennan varit tyst så länge")
	if err := val.Parse(argument); err != nil {
		return err
	}
	penna, beroring := hittaEnheter(sysInput)
	kallor := map[byte]io.Reader{}
	for typ, enhet := range map[byte]string{typPenna: penna, typBeroring: beroring} {
		fil, err := os.Open(enhet)
		if err != nil {
			return err
		}
		if *grab {
			if err := greppa(fil); err != nil {
				return fmt.Errorf("kunde inte låsa %s: %w", enhet, err)
			}
		}
		kallor[typ] = fil
	}
	if *grab {
		return lyssnaMedVila(os.Stdout, kallor, knappfil, lasBok, bevaka, time.Duration(*tak)*time.Second,
			time.Duration(*vila)*time.Second)
	}
	if *vaken {
		go hallVaken()
	}
	return lyssna(os.Stdout, kallor, knappfil, lasBok, bevaka, time.Duration(*tak)*time.Second)
}

// hittaEnheter läser enheternas namn, eftersom emulatorn numrerar dem annorlunda än plattan.
// Hittas inget namn gäller plattans nummer, som är mätta på 3.29.
func hittaEnheter(sys string) (penna, beroring string) {
	penna, beroring = enhetPenna, enhetBeroring
	mappar, _ := filepath.Glob(filepath.Join(sys, "event*"))
	for _, mapp := range mappar {
		namn, err := os.ReadFile(filepath.Join(mapp, "device", "name"))
		if err != nil {
			continue
		}
		enhet := "/dev/input/" + filepath.Base(mapp)
		switch text := strings.TrimSpace(string(namn)); {
		case text == namnPenna:
			penna = enhet
		case strings.HasPrefix(text, namnBeroring):
			beroring = enhet
		}
	}
	return penna, beroring
}

// lyssna skickar ramar till datorn tills taket nås, en enhet stängs eller skrivningen misslyckas.
func lyssna(ut io.Writer, kallor map[byte]io.Reader, knapp string, bok func() string, intervall, tak time.Duration) error {
	return lyssnaMedVila(ut, kallor, knapp, bok, intervall, tak, 0)
}

// lyssnaMedVila avslutar också när pennan varit tyst i vila. Noll betyder ingen sådan gräns.
func lyssnaMedVila(ut io.Writer, kallor map[byte]io.Reader, knapp string, bok func() string, intervall, tak,
	vila time.Duration) error {
	ramar := make(chan ram, 256)
	stangd := make(chan byte, len(kallor))
	for typ, kalla := range kallor {
		go func() {
			pump(kalla, typ, ramar)
			stangd <- typ
		}()
	}
	go func() {
		for {
			ramar <- ram{typBok, []byte(bok())}
			if knappTryckt(knapp) {
				ramar <- ram{typKnapp, nil}
			}
			time.Sleep(intervall)
		}
	}()
	slut := time.After(tak)
	senastPenna := time.Now()
	koll := time.NewTicker(intervall)
	defer koll.Stop()
	for {
		select {
		case <-koll.C:
			if vila > 0 && time.Since(senastPenna) > vila {
				return nil
			}
		case r := <-ramar:
			if r.typ == typPenna {
				senastPenna = time.Now()
			}
			if _, err := ut.Write(r.bytes()); err != nil {
				return err
			}
		case typ := <-stangd:
			return fmt.Errorf("en indataenhet stängdes (ramtyp %d)", typ)
		case <-slut:
			return nil
		}
	}
}

type vantande struct {
	drag Drag
	fore string
}

func korPennlogg(argument []string) error {
	val := flag.NewFlagSet("pennlogg", flag.ExitOnError)
	tak := val.Int("tak-s", standardTak, "avslutar efter så många sekunder")
	lista := val.String("tillatna", "", "fil med ett tillåtet dokument-id per rad")
	mapp := val.String("mapp", "", "mapp för loggarna")
	if err := val.Parse(argument); err != nil {
		return err
	}
	fil, err := os.Open(*lista)
	if err != nil {
		return err
	}
	tillatna := lasTillatna(fil)
	fil.Close()
	if len(tillatna) == 0 || *mapp == "" {
		return errors.New("inga tillåtna dokument eller ingen mapp")
	}
	enhet, err := os.Open(enhetPenna)
	if err != nil {
		return err
	}
	ramar := make(chan ram, 64)
	go pump(enhet, typPenna, ramar)
	logg := &Pennlogg{Mapp: *mapp, Tillatna: tillatna, Tak: maxLoggfil}
	var samlare Samlare
	var ko []vantande
	oppen := lasBok()
	tick := time.NewTicker(bevaka)
	defer tick.Stop()
	slut := time.After(time.Duration(*tak) * time.Second)
	for {
		select {
		case r := <-ramar:
			for _, p := range lasPoster(r.data) {
				if d := samlare.Mata(p); d != nil {
					ko = append(ko, vantande{*d, oppen})
				}
			}
		case <-tick.C:
			nu := lasBok()
			for _, v := range ko {
				logg.Drag(v.drag, v.fore, nu)
			}
			ko, oppen = ko[:0], nu
		case <-slut:
			return nil
		}
	}
}

// version 2 hittar pennan och beröringen efter namn. remarkable-redo kräver minst den.
const version = 4

func versionsrad() string {
	return fmt.Sprintf("ab13 %d", version)
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "användning: ab13 lyssna|pennlogg|version")
		os.Exit(2)
	}
	var err error
	switch os.Args[1] {
	case "lyssna":
		err = korLyssna(os.Args[2:])
	case "pennlogg":
		err = korPennlogg(os.Args[2:])
	case "version":
		fmt.Println(versionsrad())
	default:
		err = errors.New("okänt kommando: " + os.Args[1])
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
