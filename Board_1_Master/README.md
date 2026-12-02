# Board 1 — Master

- `project/`: full Vivado 2019.1 project and SDK 2019.1 workspace (application `Communication_I2C_Master`, `master.c`)
- `vivado/`: block design script and sources (same as board 2, except the UART at 115200 baud)
- `bitstream/`: exported hardware and bitstream
- `sdk_src/`: `master.c`

Sends a 22-byte frame to the PC over UART (115200 baud) every 3 ms, and a frame of 4 bytes to board 2 over I2C every 100 frames. See the [main README](../README.md).
