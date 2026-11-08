#include <stdio.h>
#include <string.h>
#include <unistd.h>

/* Valid fix modes are 1..3; there is no mode 0, so its table entry is NULL. */
static const char *MODES[] = { NULL, "1 Hz", "5 Hz", "10 Hz" };

static int read_mode(void)
{
    int mode = 1;
    char line[64];
    FILE *f = fopen("/etc/gnssd.conf", "r");
    if (!f) {
        fprintf(stderr, "gnssd: cannot open /etc/gnssd.conf, using mode 1\n");
        return 1;
    }
    while (fgets(line, sizeof line, f))
        sscanf(line, "mode=%d", &mode);
    fclose(f);
    return mode;
}

int main(void)
{
    int mode = read_mode();
    if (mode < 0 || mode > 3)
        mode = 1;
    size_t n = strlen(MODES[mode]);
    printf("gnssd: fix mode %s (%zu)\n", MODES[mode], n);
    fflush(stdout);
    for (;;) {
        printf("gnssd: fix 3D sats=9 hdop=0.9\n");
        fflush(stdout);
        sleep(30);
    }
    return 0;
}
