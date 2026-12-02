// master.c - Board 1 (I2C master + 22-byte UART frame to the PC)
//
// - Sends a 22-byte binary frame to the PC (UART, 115200 baud, 8N1).
//   Two example frames (A and B) are sent one after the other.
// - One frame every 3 ms (about 333 frames per second).
// - Every 100 frames, sends the LEDs and the display value to board 2 over I2C.
//
// Frame (22 bytes, high byte first):
//   bytes 0-1   : SYNC = 0xAA 0x55
//   byte 2      : step number (0 to 45)
//   bytes 3-10  : phases of the 8 phase shifters (1 byte each, 0 to 63)
//   bytes 11-16 : RSSI 1, RSSI 2, RSSI 3 (2 bytes each, 12-bit value: 0 to 4095)
//   bytes 17-18 : azimuth (hundredths of a degree)
//   bytes 19-20 : elevation (hundredths of a degree)
//   byte 21     : CRC-8 (polynomial 0x07, start 0x00) on bytes 0 to 20
//
// The frame is binary: no xil_printf, otherwise text gets mixed with the frames.
// To read it, open the terminal in HEX mode or use python_GUI/moniteur_trame_22o.py.

#include "platform.h"
#include "xparameters.h"
#include "xiic_l.h"
#include "xuartlite_l.h"
#include "sleep.h"

// CRC-8 (polynomial x^8 + x^2 + x + 1 = 0x07)
unsigned char compute_crc8(unsigned char *data, int size)
{
    unsigned char crc = 0x00;
    int i;
    int bit;

    for (i = 0; i < size; i++)
    {
        crc = crc ^ data[i];
        for (bit = 0; bit < 8; bit++)
        {
            if (crc & 0x80)
            {
                crc = (crc << 1) ^ 0x07;
            }
            else
            {
                crc = crc << 1;
            }
        }
    }
    return crc;
}

// Fills a 22-byte frame with the given values
void fill_frame(unsigned char *frame, int step, unsigned char *phases,
                int rssi1, int rssi2, int rssi3, int azimuth, int elevation)
{
    int i;

    frame[0] = 0xAA;                  // SYNC
    frame[1] = 0x55;
    frame[2] = step;                  // step number

    for (i = 0; i < 8; i++)           // 8 phases
    {
        frame[3 + i] = phases[i];
    }

    frame[11] = rssi1 / 256;          // RSSI 1
    frame[12] = rssi1 % 256;
    frame[13] = rssi2 / 256;          // RSSI 2
    frame[14] = rssi2 % 256;
    frame[15] = rssi3 / 256;          // RSSI 3
    frame[16] = rssi3 % 256;

    frame[17] = (azimuth >> 8) & 0xFF;     // azimuth
    frame[18] = azimuth & 0xFF;
    frame[19] = (elevation >> 8) & 0xFF;   // elevation (can be negative)
    frame[20] = elevation & 0xFF;

    frame[21] = compute_crc8(frame, 21);   // CRC on bytes 0 to 20
}

// Sends a frame byte by byte on the UART
void send_frame(unsigned char *frame, int size)
{
    int i;
    for (i = 0; i < size; i++)
    {
        XUartLite_SendByte(XPAR_UARTLITE_0_BASEADDR, frame[i]);
    }
}

int main()
{
    unsigned char frame_A[22];
    unsigned char frame_B[22];

    // Example A: step 10, RSSI 3 is medium
    unsigned char phases_A[8] = {0, 8, 16, 24, 32, 40, 48, 56};
    // Example B: step 30, RSSI 3 is strong
    unsigned char phases_B[8] = {0, 52, 40, 28, 16, 4, 56, 44};

    int slave_address = 0x42;
    unsigned char i2c_frame[4];
    int led = 1;
    int counter = 0;
    int nb_frames = 0;

    init_platform();

    //         frame    step phases    RSSI1 RSSI2 RSSI3  azimuth  elevation
    fill_frame(frame_A, 10, phases_A, 1850, 1720, 2600,  4550,    1230);   // 45.50 deg / 12.30 deg
    fill_frame(frame_B, 30, phases_B, 1500, 1950, 3100,  4610,    -250);   // 46.10 deg / -2.50 deg

    while (1)
    {
        // frame A, frame B, frame A, ...
        if (nb_frames % 2 == 0)
        {
            send_frame(frame_A, 22);
        }
        else
        {
            send_frame(frame_B, 22);
        }
        nb_frames = nb_frames + 1;

        // every 100 frames, update the I2C slave (LEDs and display)
        if (nb_frames % 100 == 0)
        {
            i2c_frame[0] = led / 256;
            i2c_frame[1] = led % 256;
            i2c_frame[2] = counter / 256;
            i2c_frame[3] = counter % 256;
            XIic_Send(XPAR_IIC_0_BASEADDR, slave_address, i2c_frame, 4, XIIC_STOP);

            led = led * 2;
            if (led > 32768)
            {
                led = 1;
            }
            counter = counter + 1;
        }

        // one frame takes 1.91 ms at 115200 baud: wait about 1 ms more
        // to get one frame every 3 ms
        usleep(1000);
    }

    cleanup_platform();
    return 0;
}
