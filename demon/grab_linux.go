//go:build linux

package main

import (
	"os"
	"syscall"
)

// greppa ger demonen ensamrätt till enheten. Kärnan släpper låset när filen stängs, alltså senast när demonen dör.
func greppa(fil *os.File) error {
	if _, _, fel := syscall.Syscall(syscall.SYS_IOCTL, fil.Fd(), eviocgrab, 1); fel != 0 {
		return fel
	}
	return nil
}
