#include <stdio.h>
#include <unistd.h>

int main(void)
{
    printf("telematics-gw: telematics gateway started\n");
    fflush(stdout);
    for (;;) {
        sleep(60);
        printf("telematics-gw: heartbeat\n");
        fflush(stdout);
    }
    return 0;
}
