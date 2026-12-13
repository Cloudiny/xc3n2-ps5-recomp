/*
 * xc3n2-ps5-recomp — PS5 Stubs & Native Replacements for Excluded PC-Only / Win32-Diag TUs
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "nxrt/audio_sink.h"
#include "nxrt/diag.h"
#include "nxrt/log.h"
#include "services/amiibo.h"
#include <pthread.h>
#include "nxrt/platform.h"
#include "nxrt/services.h"
#include "nxrt/services_api.h"
#include "nxrt/symbols.h"
#include "nxrt/tt.h"
#include "extras/framegen.h"
#include "extras/framegen_ffx.h"
#include "extras/nis_spatial.h"
#include "extras/temporal.h"
#include "extras/win_display.h"
#include "play/play_selftest.h"
#include "play/play_vpad.h"
#include "port_legal_notice.h"

PORT_LEGAL_NOTICE_RODATA(xc3n2);

#include <exception>
#include <volk.h>
#include <SDL3/SDL.h>
#include <zstd.h>

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sched.h>
#include <string>
#include <vector>

#ifdef __PROSPERO__
#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <ucontext.h>
#include <unistd.h>
#include "nxrt/memory.h"
namespace nxrt::mem { bool heap_lazy_fault(uint64_t addr); }
extern "C" {
int __wrap_lstat(const char *path, struct stat *st) { return stat(path, st); }
extern int32_t sceKernelUsleep(uint32_t microseconds);
extern int32_t sceSystemServiceHideSplashScreen(void);
extern int32_t sceSystemServiceLoadExec(const char *path, const char *const argv[]);
extern int32_t sceKernelDebugOutText(int32_t channel, const char *text);
}

static std::atomic<std::string (*)()> g_ps5_gpu_ckpt_fn{nullptr};
static std::atomic<uint64_t> g_ps5_last_frame_ns{0};
static std::atomic<bool> g_ps5_ckpt_dumped{false};

extern "C" void xc3n2_ps5_frame_heartbeat(void) {
    g_ps5_last_frame_ns.store(nxrt::platform::ticks_ns(), std::memory_order_relaxed);
    g_ps5_ckpt_dumped.store(false, std::memory_order_relaxed);
}

extern "C" void __real__ZN4nxrt3gfx21set_device_lost_extraEPFNSt3__112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEEvE(
    std::string (*fn)());
extern "C" void __wrap__ZN4nxrt3gfx21set_device_lost_extraEPFNSt3__112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEEvE(
    std::string (*fn)()) {
    g_ps5_gpu_ckpt_fn.store(fn, std::memory_order_release);
    __real__ZN4nxrt3gfx21set_device_lost_extraEPFNSt3__112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEEvE(fn);
}

extern "C" const char *xc3n2_ps5_writable_root(void);

static void *xc3n2_ps5_exit_watcher(void *) {
    for (;;) {
        sceKernelUsleep(250000);
        const uint64_t last_ns = g_ps5_last_frame_ns.load(std::memory_order_relaxed);
        if (last_ns != 0 && !g_ps5_ckpt_dumped.load(std::memory_order_relaxed)) {
            const uint64_t now_ns = nxrt::platform::ticks_ns();
            if (now_ns > last_ns && (now_ns - last_ns) > 6000000000ULL) {
                auto fn = g_ps5_gpu_ckpt_fn.load(std::memory_order_acquire);
                if (fn) {
                    g_ps5_ckpt_dumped.store(true, std::memory_order_relaxed);
                    std::string rep = fn();
                    char hang_path[256];
                    std::snprintf(hang_path, sizeof(hang_path), "%s/logs/ps5_gpu_hang.log", xc3n2_ps5_writable_root());
                    int fd = open(hang_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
                    if (fd >= 0) {
                        (void)write(fd, rep.data(), rep.size());
                        close(fd);
                    }
                    NXLOG_E("ps5_gpu", "GPU HANG CHECKPOINT REPORT:\n%s", rep.c_str());
                    nxrt::log_flush();
                }
            }
        }
        char exit_path[256];
        std::snprintf(exit_path, sizeof(exit_path), "%s/exit.flag", xc3n2_ps5_writable_root());
        if (access(exit_path, F_OK) == 0) {
            unlink(exit_path);
            nxrt::log_flush();
            sceSystemServiceLoadExec("exit", nullptr);
            _exit(0);
        }
    }
    return nullptr;
}

static uint8_t g_ps5_sigaltstack_buf[65536] __attribute__((aligned(16)));
static int g_ps5_crash_fd = -1;

static void xc3n2_ps5_sig_handler(int sig, siginfo_t *si, void *uctx) {
    uint64_t addr = si ? static_cast<uint64_t>(reinterpret_cast<uintptr_t>(si->si_addr)) : 0;
    /* First try lazy heap demand-commit if fault is in guest heap */
    if ((sig == SIGSEGV || sig == SIGBUS) && addr && nxrt::mem::heap_lazy_fault(addr)) {
        return;
    }
    int fd = g_ps5_crash_fd;
    if (fd < 0) fd = open("/data/xc3n2-ps5/logs/ps5_crash.log", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        (void)write(fd, "[xc3n2-ps5] SIG_ENTER\n", 21);
    }
    uint64_t rip = 0, rsp = 0, rbp = 0, rax = 0, trapno = 0, err = 0;
    int si_code = si ? si->si_code : 0;
    if (uctx) {
        ucontext_t *uc = reinterpret_cast<ucontext_t *>(uctx);
        rip = static_cast<uint64_t>(uc->uc_mcontext.mc_rip);
        rsp = static_cast<uint64_t>(uc->uc_mcontext.mc_rsp);
        rbp = static_cast<uint64_t>(uc->uc_mcontext.mc_rbp);
        rax = static_cast<uint64_t>(uc->uc_mcontext.mc_rax);
        trapno = static_cast<uint64_t>(uc->uc_mcontext.mc_trapno);
        err = static_cast<uint64_t>(uc->uc_mcontext.mc_err);
    }
    uint64_t ret0 = 0, ret1 = 0;
    if (rsp >= 0x100000ULL && (rsp & 7ULL) == 0) ret0 = *reinterpret_cast<const uint64_t *>(static_cast<uintptr_t>(rsp));
    if (rbp >= 0x100000ULL && (rbp & 7ULL) == 0) ret1 = *reinterpret_cast<const uint64_t *>(static_cast<uintptr_t>(rbp + 8));
    char msg[1024];
    int n = std::snprintf(
        msg, sizeof(msg),
        "\n[xc3n2-ps5] FATAL SIGNAL %d (si_code=%d trap=%llu err=0x%llx) addr=0x%llx rip=0x%llx (pie_off=0x%llx) rax=0x%llx ret0=0x%llx ret1=0x%llx rsp=0x%llx rbp=0x%llx\n",
        sig, si_code,
        static_cast<unsigned long long>(trapno),
        static_cast<unsigned long long>(err),
        static_cast<unsigned long long>(addr),
        static_cast<unsigned long long>(rip),
        static_cast<unsigned long long>(rip >= 0x400000ULL ? (rip - 0x400000ULL) : rip),
        static_cast<unsigned long long>(rax),
        static_cast<unsigned long long>(ret0),
        static_cast<unsigned long long>(ret1),
        static_cast<unsigned long long>(rsp),
        static_cast<unsigned long long>(rbp)
    );
    if (fd >= 0) {
        if (n > 0) (void)write(fd, msg, static_cast<size_t>(n));
        if (rip >= 0x400000ULL && rip < 0x8000000000ULL) {
            const uint8_t *code = reinterpret_cast<const uint8_t *>(static_cast<uintptr_t>(rip));
            char cbuf[128];
            int cn = std::snprintf(cbuf, sizeof(cbuf),
                "  bytes@rip: %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x %02x\n",
                code[0], code[1], code[2], code[3], code[4], code[5], code[6], code[7],
                code[8], code[9], code[10], code[11], code[12], code[13], code[14], code[15]);
            if (cn > 0) (void)write(fd, cbuf, static_cast<size_t>(cn));
        }
        if (rsp >= 0x10000ULL) {
            const uint64_t *sp = reinterpret_cast<const uint64_t *>(static_cast<uintptr_t>(rsp));
            char sbuf[512];
            int sn = 0;
            for (int i = 0; i < 8 && static_cast<size_t>(sn) + 64 < sizeof(sbuf); ++i) {
                uint64_t v = sp[i];
                uint64_t po = v >= 0x400000ULL ? (v - 0x400000ULL) : v;
                sn += std::snprintf(sbuf + sn, sizeof(sbuf) - static_cast<size_t>(sn),
                                    "  [rsp+%02d] = 0x%llx (pie_off=0x%llx)\n",
                                    i * 8, static_cast<unsigned long long>(v),
                                    static_cast<unsigned long long>(po));
            }
            if (sn > 0) (void)write(fd, sbuf, static_cast<size_t>(sn));
        }
        close(fd);
    }
    (void)sceKernelDebugOutText(0, msg);
    _exit(128 + sig);
}

extern "C" void xc3n2_ps5_install_sig_handlers(void) {
    stack_t ss{};
    ss.ss_sp = g_ps5_sigaltstack_buf;
    ss.ss_size = sizeof(g_ps5_sigaltstack_buf);
    ss.ss_flags = 0;
    int r_alt = sigaltstack(&ss, nullptr);
    struct sigaction sa{};
    sa.sa_sigaction = xc3n2_ps5_sig_handler;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigemptyset(&sa.sa_mask);
    int r_segv = sigaction(SIGSEGV, &sa, nullptr);
    int r_bus  = sigaction(SIGBUS, &sa, nullptr);
    int r_ill  = sigaction(SIGILL, &sa, nullptr);
    int r_abrt = sigaction(SIGABRT, &sa, nullptr);
    int r_fpe  = sigaction(SIGFPE, &sa, nullptr);
    int r_trap = sigaction(SIGTRAP, &sa, nullptr);
    int r_sys  = sigaction(SIGSYS, &sa, nullptr);
    signal(SIGPIPE, SIG_IGN);
    char sig_path[256];
    std::snprintf(sig_path, sizeof(sig_path), "%s/logs/ps5_sig.log", xc3n2_ps5_writable_root());
    FILE *fp = std::fopen(sig_path, "a");
    if (fp) {
        std::fprintf(fp, "sigaction rc: ALT=%d SEGV=%d BUS=%d ILL=%d ABRT=%d FPE=%d TRAP=%d SYS=%d\n",
                     r_alt, r_segv, r_bus, r_ill, r_abrt, r_fpe, r_trap, r_sys);
        std::fclose(fp);
    }
}

static const char *xc3n2_ps5_resolve_writable_root(void) {
    static char g_wroot[128] = {0};
    if (g_wroot[0]) return g_wroot;
    /* All-in-One .ffpkg mounted read-only at /app0 -> writable state lives in /data/xc3n2-ps5 */
    if (access("/app0/game/program/1/exefs/main", F_OK) == 0 ||
        access("/app0/game/exefs/main", F_OK) == 0) {
        std::snprintf(g_wroot, sizeof(g_wroot), "/data/xc3n2-ps5");
        return g_wroot;
    }
    static const char *const kRoots[] = {
        "/mnt/ext1/xc3n2-ps5",
        "/mnt/ext0/xc3n2-ps5",
        "/mnt/usb0/xc3n2-ps5",
        "/data/xc3n2-ps5",
    };
    for (const char *r : kRoots) {
        char p1[256], p2[256];
        std::snprintf(p1, sizeof(p1), "%s/game/program/1/exefs/main", r);
        std::snprintf(p2, sizeof(p2), "%s/game/exefs/main", r);
        if (access(p1, F_OK) == 0 || access(p2, F_OK) == 0) {
            std::snprintf(g_wroot, sizeof(g_wroot), "%s", r);
            return g_wroot;
        }
    }
    std::snprintf(g_wroot, sizeof(g_wroot), "/data/xc3n2-ps5");
    return g_wroot;
}

extern "C" const char *xc3n2_ps5_writable_root(void) {
    return xc3n2_ps5_resolve_writable_root();
}

static void xc3n2_ps5_seed_file_if_missing(const char *src, const char *dst) {
    if (access(dst, F_OK) == 0 || access(src, F_OK) != 0) return;
    FILE *in = std::fopen(src, "rb");
    if (!in) return;
    FILE *out = std::fopen(dst, "wb");
    if (!out) { std::fclose(in); return; }
    char buf[4096];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof(buf), in)) > 0) {
        std::fwrite(buf, 1, n, out);
    }
    std::fclose(out);
    std::fclose(in);
}

__attribute__((constructor(101)))
static void xc3n2_ps5_early_boot_init(void) {
    (void)sceSystemServiceHideSplashScreen();
    const char *wroot = xc3n2_ps5_resolve_writable_root();
    ::mkdir("/data/xc3n2-ps5", 0777);
    ::mkdir(wroot, 0777);
    char logs_dir[256], ini_path[256], log_path[256], crash_path[256], early_path[256];
    std::snprintf(logs_dir, sizeof(logs_dir), "%s/logs", wroot);
    ::mkdir(logs_dir, 0777);
    std::snprintf(ini_path, sizeof(ini_path), "%s/xc3n2.ini", wroot);
    std::snprintf(log_path, sizeof(log_path), "%s/logs/xc3n2_boot.log", wroot);
    std::snprintf(crash_path, sizeof(crash_path), "%s/logs/ps5_crash.log", wroot);
    std::snprintf(early_path, sizeof(early_path), "%s/logs/ps5_early.log", wroot);
    xc3n2_ps5_seed_file_if_missing("/app0/xc3n2.ini", ini_path);
    (void)chdir(wroot);
    setenv("NXRT_INI", ini_path, 0);
    setenv("NXRT_LOG", log_path, 0);
    /* PS5 RADV NAVI21 stability & Switch 2 Wave32 parity (omit gewave32: NGG GS hangs in Wave32 on PS5 NAVI21) */
    setenv("RADV_DEBUG", "nonggc,zerovram", 0);
    setenv("RADV_PERFTEST", "cswave32,pswave32", 0);
    g_ps5_crash_fd = open(crash_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    xc3n2_ps5_install_sig_handlers();
    std::set_terminate([]() {
        const char *m = "[xc3n2-ps5] std::terminate() called!\n";
        char p[256];
        std::snprintf(p, sizeof(p), "%s/logs/ps5_crash.log", xc3n2_ps5_resolve_writable_root());
        int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd >= 0) { (void)write(fd, m, std::strlen(m)); close(fd); }
        nxrt::log_flush();
        _exit(99);
    });
    std::atexit([]() {
        const char *m = "[xc3n2-ps5] atexit() called (normal exit)\n";
        char p[256];
        std::snprintf(p, sizeof(p), "%s/logs/ps5_exit.log", xc3n2_ps5_resolve_writable_root());
        int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd >= 0) { (void)write(fd, m, std::strlen(m)); close(fd); }
        nxrt::log_flush();
    });
    pthread_t wt;
    if (pthread_create(&wt, nullptr, xc3n2_ps5_exit_watcher, nullptr) == 0) {
        pthread_detach(wt);
    }
    FILE *fp = std::fopen(early_path, "w");
    if (fp) {
        char legal_banner[256];
        std::fprintf(fp, "[xc3n2-ps5] early constructor OK (wroot=%s), entering main()\n", wroot);
        if (port_legal_notice_format_banner(legal_banner, sizeof(legal_banner)) > 0) {
            std::fprintf(fp, "[xc3n2-ps5] %s\n", legal_banner);
        }
        std::fflush(fp);
        std::fclose(fp);
    }
    (void)sceKernelDebugOutText(0, "[xc3n2-ps5] early constructor OK\n");
}
#endif

/* ---- C / PGO / Win32 / SDL3 / ZSTD-compress symbols ---- */
extern "C" {

extern FILE *__real_fopen(const char *path, const char *mode);
FILE *__wrap_fopen(const char *path, const char *mode) {
    if (!path || !std::strchr(path, '\\')) return __real_fopen(path, mode);
    char norm[2048];
    size_t i = 0;
    while (path[i] && i + 1 < sizeof(norm)) {
        norm[i] = (path[i] == '\\') ? '/' : path[i];
        ++i;
    }
    norm[i] = '\0';
    return __real_fopen(norm, mode);
}

int __llvm_profile_write_file(void) { return 0; }
int fork(void) { errno = ENOSYS; return -1; }
long pathconf(const char *path, int name) { (void)path; (void)name; return 4096; }

void Sleep(uint32_t ms) {
    if (ms == 0) { sched_yield(); return; }
#ifdef __PROSPERO__
    sceKernelUsleep(ms * 1000u);
#endif
}

int SwitchToThread(void) { sched_yield(); return 1; }

/* ---- Real x86_64 SysV ABI Win32 Fiber emulation for PS5 (Monolith Soft coroutine fibers) ---- */
struct Ps5WinFiber {
    void *sp;
    void *stack_base;
    size_t stack_size;
    void *data;
    int is_self;
};

extern void xc3n2_ps5_fiber_swap(void **save, void *load);
extern void xc3n2_ps5_fiber_entry(void);
__asm__(".text\n"
        ".globl xc3n2_ps5_fiber_swap\n"
        ".type xc3n2_ps5_fiber_swap, @function\n"
        ".p2align 4\n"
        "xc3n2_ps5_fiber_swap:\n"
        "    .cfi_startproc\n"
        "    pushq %rbp\n"
        "    pushq %rbx\n"
        "    pushq %r12\n"
        "    pushq %r13\n"
        "    pushq %r14\n"
        "    pushq %r15\n"
        "    subq $16, %rsp\n"
        "    stmxcsr 8(%rsp)\n"
        "    fnstcw (%rsp)\n"
        "    movq %rsp, (%rdi)\n"
        "    movq %rsi, %rsp\n"
        "    fldcw (%rsp)\n"
        "    ldmxcsr 8(%rsp)\n"
        "    addq $16, %rsp\n"
        "    popq %r15\n"
        "    popq %r14\n"
        "    popq %r13\n"
        "    popq %r12\n"
        "    popq %rbx\n"
        "    popq %rbp\n"
        "    ret\n"
        "    .cfi_endproc\n"
        ".size xc3n2_ps5_fiber_swap, .-xc3n2_ps5_fiber_swap\n"
        ".globl xc3n2_ps5_fiber_entry\n"
        ".type xc3n2_ps5_fiber_entry, @function\n"
        ".p2align 4\n"
        "xc3n2_ps5_fiber_entry:\n"
        "    movq %r13, %rdi\n"
        "    callq *%r12\n"
        "    ud2\n"
        ".size xc3n2_ps5_fiber_entry, .-xc3n2_ps5_fiber_entry\n");

static thread_local Ps5WinFiber *tl_ps5_fiber_cur = nullptr;
static thread_local Ps5WinFiber tl_ps5_fiber_own{};

void *ConvertThreadToFiber(void *param) {
    if (!tl_ps5_fiber_cur) {
        std::memset(&tl_ps5_fiber_own, 0, sizeof(tl_ps5_fiber_own));
        tl_ps5_fiber_own.is_self = 1;
        tl_ps5_fiber_own.data = param;
        tl_ps5_fiber_cur = &tl_ps5_fiber_own;
    } else {
        tl_ps5_fiber_cur->data = param;
    }
    return tl_ps5_fiber_cur;
}

int ConvertFiberToThread(void) {
    tl_ps5_fiber_cur = nullptr;
    return 1;
}

void *CreateFiber(size_t stack, void (*fn)(void *), void *param) {
    if (!fn) return nullptr;
    auto *f = static_cast<Ps5WinFiber *>(std::calloc(1, sizeof(Ps5WinFiber)));
    if (!f) return nullptr;
    size_t sz = stack ? stack : (2u << 20);
    if (sz < (1u << 20)) sz = (1u << 20);
    sz = (sz + 0xFFFFu) & ~static_cast<size_t>(0xFFFFu);
    void *mem = nullptr;
    if (posix_memalign(&mem, 0x4000u, sz) != 0 || !mem) {
        std::free(f);
        return nullptr;
    }
    f->stack_base = mem;
    f->stack_size = sz;
    f->data = param;
    f->is_self = 0;

    auto *top = reinterpret_cast<uint64_t *>((reinterpret_cast<uintptr_t>(mem) + sz) & ~static_cast<uintptr_t>(15u));
    uint64_t *sp = top - 9;  /* ret pops sp[8] -> rsp == top (16B-aligned before callq *%r12) */
    sp[0] = 0x037fULL;       /* x87 FCW */
    sp[1] = 0x1f80ULL;       /* MXCSR */
    sp[2] = 0;               /* r15 */
    sp[3] = 0;               /* r14 */
    sp[4] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(param)); /* r13 */
    sp[5] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(fn));    /* r12 */
    sp[6] = 0;               /* rbx */
    sp[7] = 0;               /* rbp */
    sp[8] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(&xc3n2_ps5_fiber_entry));
    f->sp = sp;
    return f;
}

void DeleteFiber(void *fiber) {
    auto *f = static_cast<Ps5WinFiber *>(fiber);
    if (!f || f->is_self) return;
    if (f->stack_base) std::free(f->stack_base);
    std::free(f);
}

void SwitchToFiber(void *fiber) {
    auto *to = static_cast<Ps5WinFiber *>(fiber);
    Ps5WinFiber *from = tl_ps5_fiber_cur;
    if (!from || !to || from == to) return;
    tl_ps5_fiber_cur = to;
    xc3n2_ps5_fiber_swap(&from->sp, to->sp);
}

void *GetCurrentFiber(void) { return tl_ps5_fiber_cur; }
void *GetFiberData(void) { return tl_ps5_fiber_cur ? tl_ps5_fiber_cur->data : nullptr; }
int IsThreadAFiber(void) { return tl_ps5_fiber_cur != nullptr ? 1 : 0; }

Uint64 SDLCALL SDL_GetTicksNS(void) { return nxrt::platform::ticks_ns(); }
const char * SDLCALL SDL_GetError(void) { return ""; }
void SDLCALL SDL_free(void *mem) { std::free(mem); }
char * SDLCALL SDL_GetClipboardText(void) { char *p = (char *)std::malloc(1); if (p) p[0] = '\0'; return p; }
SDL_Keycode SDLCALL SDL_GetKeyFromScancode(SDL_Scancode sc, SDL_Keymod mod, bool key_event) {
    (void)sc; (void)mod; (void)key_event; return 0;
}
SDL_JoystickID SDLCALL SDL_AttachVirtualJoystick(const SDL_VirtualJoystickDesc *desc) { (void)desc; return 0; }
bool SDLCALL SDL_DetachVirtualJoystick(SDL_JoystickID id) { (void)id; return false; }
SDL_Joystick * SDLCALL SDL_OpenJoystick(SDL_JoystickID id) { (void)id; return nullptr; }
void SDLCALL SDL_CloseJoystick(SDL_Joystick *joy) { (void)joy; }
bool SDLCALL SDL_SetJoystickVirtualAxis(SDL_Joystick *joy, int axis, Sint16 val) { (void)joy; (void)axis; (void)val; return false; }
bool SDLCALL SDL_SetJoystickVirtualButton(SDL_Joystick *joy, int btn, bool down) { (void)joy; (void)btn; (void)down; return false; }
bool SDLCALL SDL_SendJoystickVirtualSensorData(SDL_Joystick *joy, SDL_SensorType type, Uint64 ts, const float *data, int n) {
    (void)joy; (void)type; (void)ts; (void)data; (void)n; return false;
}

size_t ZSTD_compressBound(size_t srcSize) { return srcSize + (srcSize >> 8) + 512; }
size_t ZSTD_compress(void *dst, size_t cap, const void *src, size_t srcSize, int level) {
    (void)dst; (void)cap; (void)src; (void)srcSize; (void)level;
    return static_cast<size_t>(-1);
}
ZSTD_CCtx *ZSTD_createCCtx(void) { return nullptr; }
size_t ZSTD_freeCCtx(ZSTD_CCtx *cctx) { (void)cctx; return 0; }
size_t ZSTD_compressCCtx(ZSTD_CCtx *cctx, void *dst, size_t cap, const void *src, size_t srcSize, int level) {
    (void)cctx; (void)dst; (void)cap; (void)src; (void)srcSize; (void)level;
    return static_cast<size_t>(-1);
}

}  // extern "C"

/* ---- nxrt::crash & symbols ---- */
namespace nxrt {
void crash_install(const CrashOptions &) {}
uint32_t crash_exceptions_reported() { return 0; }
std::string crash_report_path() { return std::string(xc3n2_ps5_writable_root()) + "/logs/crash.log"; }
void crash_set_hint(const char *) {}

size_t symbols_load_map(const char *) { return 0; }
std::string symbols_map_path() { return {}; }
SymbolInfo symbols_lookup(uint64_t) { return {}; }
std::string symbols_describe(uint64_t addr) {
    char b[32];
    std::snprintf(b, sizeof(b), "0x%llx", static_cast<unsigned long long>(addr));
    return b;
}
}  // namespace nxrt

/* ---- nxrt::kernel::starvation_guard ---- */
namespace nxrt::kernel {
void starvation_guard_start() {}
void starvation_guard_stop() {}
}  // namespace nxrt::kernel

/* ---- nxrt::extras (PC-only DLSS / Streamline / XeSS / Win32 HDR / FFX DLL) ---- */
namespace nxrt::extras {
bool query_display_hdr(void *, DisplayHdrInfo *out) {
    if (!out) return false;
    *out = DisplayHdrInfo{};
    return false;
}
PFN_vkGetInstanceProcAddr streamline_preinit() { return nullptr; }
void streamline_shutdown() {}
void *streamline_proc(const char *) { return nullptr; }
void streamline_check_framegen(VkPhysicalDevice) {}
bool streamline_framegen_available() { return false; }
bool streamline_framegen_files() { return false; }

bool ffx_fg_wanted() { return false; }
uint32_t ffx_fg_extra_queues(uint32_t) { return 0; }
void ffx_fg_install(nxrt::gfx::Device &, uint32_t) {}
bool ffx_fg_owns_swapchain() { return false; }
bool ffx_fg_files() { return false; }

bool framegen_requested() { return false; }
bool framegen_running() { return false; }
bool framegen_vsync_paused() { return false; }
uint64_t framegen_take_sleep_ns() { return 0; }
double framegen_pace(double game_fps, bool, float) { return game_fps; }
float framegen_shown_ratio() { return 1.0f; }
void framegen_inputs(void *, VkCommandBuffer, const FramegenInputs &) {}
void framegen_hudless(VkCommandBuffer, VkImage, VkImageView, VkFormat, VkExtent2D) {}
void framegen_present_begin(VkCommandBuffer, VkExtent2D, VkExtent2D, const int *, bool, bool) {}
void framegen_present_end() {}
void framegen_swapchain_reset() {}
void framegen_shutdown(void *) {}

bool temporal_dlss_available() { return false; }
bool temporal_dlss_started() { return false; }
TemporalBackend *temporal_dlss(void *, bool) { return nullptr; }
bool temporal_xess_available() { return false; }
bool temporal_xess_ready() { return false; }
TemporalBackend *temporal_xess(void *) { return nullptr; }
void xess_instance_setup(const std::vector<VkExtensionProperties> &, std::vector<const char *> &) {}
void xess_device_setup(VkInstance, VkPhysicalDevice, const std::vector<VkExtensionProperties> &, std::vector<const char *> &, void **) {}
void xess_shutdown() {}
}  // namespace nxrt::extras

/* ---- nxrt::play::SelfTest ---- */
namespace nxrt::play {
bool SelfTest::parse(const std::string &, std::string *) { return false; }
void SelfTest::tick(nxrt::gfx::Renderer *, nxrt::FrameLimiter *, SelfTestHost *) {}
}  // namespace nxrt::play

/* ---- nxrt::services (album) ---- */
namespace nxrt::services {
std::shared_ptr<nxrt::ipc::Service> make_screenshot_app() { return nullptr; }
}  // namespace nxrt::services

/* ---- nxrt::tt (testtools disabled in PS5 production build) ---- */
namespace nxrt::tt {
namespace detail {
std::atomic<uint32_t> svc_every{0};
void on_svc(Ctx *) {}
}  // namespace detail
bool init() { return false; }
void shutdown() {}
bool enabled() { return false; }
bool deterministic() { return false; }
bool finished() { return false; }
void end_run(int, const char *, const std::string &) {}
void rng_fill(void *p, size_t n) { if (p && n) arc4random_buf(p, n); }
void set_exit_handler(void (*)(int)) {}
void set_key_sink(bool (*)(const char *, bool)) {}
void set_mouse_sink(void (*)(double, double)) {}
void set_screenshot_provider(bool (*)(const char *, void *), void *) {}
bool virtual_sleep(int64_t) { return false; }
bool virtual_tick(uint64_t *) { return false; }
}  // namespace nxrt::tt

/* ---- Additional nxrt 2026-12 PS5 stubs ---- */
namespace nxrt {
size_t symbols_guest_count() { return 0; }
std::string symbols_maps_report() { return "ps5"; }
std::string symbols_self_check() { return "ok"; }
std::string symbols_describe_guest(uint64_t) { return {}; }
std::string crash_build_report(const os::FaultInfo &) { return "ps5_fault"; }
namespace detail {
size_t capture_stack(const os::ThreadContext *, uint64_t *, size_t) { return 0; }
}  // namespace detail
namespace mem {
uint64_t alias_base() { return 0x2800000000ULL; } /* 160 GiB: inside PS5 W3 [144,256) GiB, avoiding libc mspace at 0x20_0000_0000 */
void release_alias_guard() {}
bool is_readable(uint64_t addr, uint64_t size) { return is_mapped(addr, size); }
}  // namespace mem
namespace platform {
bool center_window() { return true; }
}  // namespace platform
namespace play {
bool vpad_command(const char *) { return false; }
}  // namespace play
namespace media {
struct NvDec;
struct NvDecPicture;
NvDec *nvdec_create(int, int, int, std::string *why) {
    if (why) *why = "NVDEC unavailable on PS5 (using libavcodec VP9)";
    return nullptr;
}
bool nvdec_decode(NvDec *, const uint8_t *, size_t, int64_t, std::vector<NvDecPicture> *) { return false; }
void nvdec_destroy(NvDec *) {}
#if !NXRT_HAVE_LIBVPX && !NXRT_HAVE_DAV1D
bool media_film_range_hit(uint64_t, uint64_t) { return false; }
bool media_film_active() { return false; }
void media_drain_signals(::Ctx *) {}
#endif
}  // namespace media
namespace extras {
void set_dlss_preset_live(const char *) {}
std::string dlss_preset_current() { return "off"; }
bool NisSpatial::init(gfx::Device &) { return false; }
void NisSpatial::shutdown() { dev_ = nullptr; }
VkImageView NisSpatial::upscale(VkCommandBuffer, VkImageView, VkExtent2D, VkExtent2D, VkExtent2D, bool, float, float) {
    return VK_NULL_HANDLE;
}
bool NisSpatial::supports(VkExtent2D, VkExtent2D) const { return false; }
}  // namespace extras
namespace audio {
std::shared_ptr<AudioSink> make_platform_sink() { return make_xaudio2_sink(); }
std::shared_ptr<AudioSink> make_sdl_sink() { return make_xaudio2_sink(); }
}  // namespace audio
namespace tt {
void frame_boundary(::Ctx *) {}
uint64_t wall_filetime() {
    struct timespec ts{};
    clock_gettime(CLOCK_REALTIME, &ts);
    return (static_cast<uint64_t>(ts.tv_sec) * 10000000ULL) + 116444736000000000ULL +
           (static_cast<uint64_t>(ts.tv_nsec) / 100ULL);
}
}  // namespace tt
namespace platform {
bool display_size(int, int *w, int *h) {
    if (w) *w = 1920;
    if (h) *h = 1080;
    return true;
}
}  // namespace platform
namespace services::amiibo {
std::wstring find_controller() { return {}; }
std::optional<Tag> scan(const std::wstring &, nxrt::CancelToken) { return std::nullopt; }
}  // namespace services::amiibo
}  // namespace nxrt
