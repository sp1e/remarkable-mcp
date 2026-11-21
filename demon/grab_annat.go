//go:build !linux

package main

import (
	"errors"
	"os"
)

func greppa(*os.File) error { return errors.New("pennlåset finns bara på plattan") }
