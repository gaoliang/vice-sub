package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

func main() {
	executable, err := os.Executable()
	if err == nil {
		root := filepath.Dir(executable)
		runtime := filepath.Join(root, "Runtime")
		command := exec.Command(filepath.Join(runtime, "pythonw.exe"), "-E", "-s", "-B", filepath.Join(root, "App", "main.py"))
		command.Dir = root
		command.Env = append(os.Environ(),
			"TCL_LIBRARY="+filepath.Join(runtime, "tcl", "tcl8.6"),
			"TK_LIBRARY="+filepath.Join(runtime, "tcl", "tk8.6"))
		err = command.Start()
	}
	if err != nil {
		showError("Could not launch ViceSub. Extract the entire ZIP before opening it.\n\n" + err.Error())
	}
}

func showError(message string) {
	user32 := syscall.NewLazyDLL("user32.dll")
	box := user32.NewProc("MessageBoxW")
	text, _ := syscall.UTF16PtrFromString(message)
	title, _ := syscall.UTF16PtrFromString("ViceSub")
	box.Call(0, uintptr(unsafe.Pointer(text)), uintptr(unsafe.Pointer(title)), 0x10)
}
