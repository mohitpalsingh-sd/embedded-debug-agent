#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define CHUNK_MB 16

static int read_buffer_mb(void)
{
    int mb = 32;
    char line[64];
    FILE *f = fopen("/etc/logshipper.conf", "r");
    if (!f)
        return mb;
    while (fgets(line, sizeof line, f))
        sscanf(line, "buffer_mb=%d", &mb);
    fclose(f);
    return mb;
}

int main(void)
{
    int mb = read_buffer_mb();
    printf("logshipper: allocating a %d MB upload buffer\n", mb);
    fflush(stdout);
    for (int done = 0; done < mb; done += CHUNK_MB) {
        char *p = malloc((size_t)CHUNK_MB << 20);
        if (!p) {
            fprintf(stderr, "logshipper: allocation failed at %d MB\n", done);
            return 1;
        }
        memset(p, 0xA5, (size_t)CHUNK_MB << 20); /* touch it, so the memory is really used */
        printf("logshipper: buffer %d/%d MB\n", done + CHUNK_MB, mb);
        fflush(stdout);
    }
    printf("logshipper: buffer ready, uploading\n");
    fflush(stdout);
    for (;;) {
        sleep(60);
        printf("logshipper: uploaded batch\n");
        fflush(stdout);
    }
    return 0;
}
