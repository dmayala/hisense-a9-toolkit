// SPDX-License-Identifier: Apache-2.0
// Offline-built diagnostic. Reuse the previously qualified small Surface path.
// No camera, microphone, display capture, property writes, or fallback codec.
#include <errno.h>
#define HVENC_WIDTH 640
#define HVENC_HEIGHT 480
#define main original_qualification_main
#include "../mainline/video/qualification/qualify.c"
#undef main

static void result(int mode, int rc, int identity, int inputs,
                   const struct output *out, int mux, int samples) {
    char line[512];
    snprintf(line,sizeof(line),
        "HVENC_RESULT r60=1 width=640 height=480 mode=%d status=%d encoder_named=%d surface_frames=%d "
        "encoded_frames=%d encoder_eos=%d muxer_ok=%d mp4_frames=%d bytes=%" PRId64,
        mode,rc,identity,inputs,out->frames,out->eos,mux,samples,out->bytes);
    puts(line);fflush(stdout);__android_log_write(ANDROID_LOG_INFO,"A9HVEnc",line);
}

int main(int argc, char **argv) {
    // Parse before touching Binder, graphics or a codec. Output is always new.
    if (argc!=3) return 2;
    int mode=!strcmp(argv[1],"create-avc") ? 1 :
             !strcmp(argv[1],"create-hevc") ? 2 :
             !strcmp(argv[1],"encode-avc") ? 3 : 0;
    if (!mode) return 2;
    struct stat st;
    if (lstat(argv[2],&st) || !S_ISDIR(st.st_mode) || st.st_uid!=getuid() ||
        (st.st_mode & 0077)) return 2;
    char path[1024];
    if (snprintf(path,sizeof(path),"%s/output.mp4",argv[2]) >= (int)sizeof(path)) return 2;
    if (!lstat(path,&st) || errno!=ENOENT) return 2;
    struct sigaction sa={0};sa.sa_handler=expired;sigemptyset(&sa.sa_mask);
    if (sigaction(SIGALRM,&sa,NULL)) return 2;
    alarm(mode==3 ? 35 : 12);
    int rc=-1,identity=0,inputs=0,mux=0,samples=0;
    struct output out={.track=-1,.last=-1};
    mark(60+mode,0,0,0);
    if (mode<3) {
        AMediaCodec *codec=named(mode==1 ? "c2.v4l2.avc.encoder" :
                                         "c2.v4l2.hevc.encoder",&identity);
        rc=codec && identity ? 0 : -1;
        mark(60+mode,1,rc,0);
        if (codec) {
            mark(64,0,rc,0);
            int released=AMediaCodec_delete(codec);
            mark(64,1,released,0);
            if (!rc) rc=released;
        }
    } else {
        rc=encode(path,&identity,&inputs,&out,&mux);
        if (!rc) {
            int64_t duration=0,span=0;
            mark(12,0,0,0);rc=inspect(path,&samples,&duration,&span);
            mark(12,1,rc,samples);
            if (!rc) {
                int fd=-1,width=0,height=0;AMediaFormat *fmt=NULL;
                AMediaExtractor *ex=extract(path,&fd,&fmt,"video/avc");
                if (!ex || !AMediaFormat_getInt32(fmt,AMEDIAFORMAT_KEY_WIDTH,&width) ||
                    !AMediaFormat_getInt32(fmt,AMEDIAFORMAT_KEY_HEIGHT,&height) ||
                    width!=HVENC_WIDTH || height!=HVENC_HEIGHT) rc=-26;
                if (ex) AMediaExtractor_delete(ex);
                if (fmt) AMediaFormat_delete(fmt);
                if (fd>=0) close(fd);
            }
        }
        mark(63,1,rc,out.frames);
    }
    result(mode,rc,identity,inputs,&out,mux,samples);alarm(0);
    return rc==0 ? 0 : 1;
}
