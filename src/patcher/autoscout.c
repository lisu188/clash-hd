/* 100x100 Complete HD only. No imports, runtime or global data. The installer
 * passes the relocated image and a zero-filled, private state allocation.
 * Regenerate the Python emitter with tools/compile_autoscout.py. */
typedef unsigned char U8;
typedef unsigned short U16;
typedef unsigned int U32;
typedef char require_x86[sizeof(void *) == 4 ? 1 : -1];

#define N 100
#define CELLS (N * N)
#define SLOTS 500
#define NONE 0xffff
#define INF 0x7fffffff
#define U16_AT(p) (*(U16 *)(p))
#define U32_AT(p) (*(U32 *)(p))
#define AT(va) (s->image + ((va) - 0x400000))
#define GLOBAL(va) U32_AT(AT(va))
#define STACK(i) (s->game + 0x23ee6 + (i) * 725)
#define CELL(x, y) ((x) * N + (y))
#define OCC(k) U16_AT(s->game + 0x87d56 + (k) * 2)
#define IN(x, y) ((unsigned)(x) < s->width && (unsigned)(y) < s->height)
#define QUEUE(a) U32_AT((a) + 316)
#define OFF(s, i) ((s)->owner[i] = (s)->reason[i] = 0)

typedef struct {
    U8 *image, *game;
    U32 player, width, height, busy, actor, day[5];
    U32 moves, stops, passes;
    U8 owner[SLOTS]; /* 0 unassigned, 1..5 owner. Never serialized. */
    U8 contacts[SLOTS];
    U8 known[CELLS];    /* direct sight only, no hidden map contents */
    U8 excluded[CELLS]; /* already visited or rejected first steps */
    U16 costs[CELLS], first[CELLS];
    U32 distance[CELLS];
    U16 heap[CELLS + 1], index[CELLS];
    int count;
    U8 reason[SLOTS]; /* caption only, cleared with the army's assignment */
} State;
typedef char check_reserve[sizeof(State) <= 0x24000 ? 1 : -1];
enum { ENEMY_SEEN = 4, TRAP_TRIGGERED = 5 };

/* Watcom's register ABI differs from cdecl. Native calls may change EBX,
 * ESI, EDI and EBP. The route planner alone consumes a fifth argument. */
#pragma warning(push)
#pragma warning(disable : 4100) /* naked adapters address cdecl arguments by stack offset */
static __declspec(naked) U32 invoke(U8 *target, U32 a, U32 d, U32 b, U32 c)
{
    __asm {
        push ebp
        push ebx
        push esi
        push edi
        mov eax, [esp + 24]
        mov edx, [esp + 28]
        mov ebx, [esp + 32]
        mov ecx, [esp + 36]
        call dword ptr [esp + 20]
        cld
        pop edi
        pop esi
        pop ebx
        pop ebp
        ret
    }
}

static __declspec(naked) U32 *plan(U8 *target, U32 id, int x, int y, int nx, int ny)
{
    __asm {
        push ebp
        push ebx
        push esi
        push edi
        mov eax, [esp + 24]
        mov edx, [esp + 28]
        mov ebx, [esp + 32]
        mov ecx, [esp + 36]
        push dword ptr [esp + 40]
        call dword ptr [esp + 24]
        cld
        pop edi
        pop esi
        pop ebx
        pop ebp
        ret
    }
}

#pragma warning(pop)
#define CALL(va, arg) invoke(AT(va), (U32)(arg), 0, 0, 0)

static void clear(void *destination, U32 size_bytes)
{
    __asm {
        mov edi, destination
        mov ecx, size_bytes
        xor eax, eax
        cld
        rep stosb
    }
}

static int ready(State *s)
{
    U8 *g = s->game;
    U32 p = s->player;
    return g && (U32)g == GLOBAL(0x5202e4) && p < 5 && p == GLOBAL(0x5202ec) && U32_AT(g + 0x23ec3) == p &&
           U32_AT(g + 0x23ec7) == p && U32_AT(g + 0x222f8 + p * 1423) == 1 &&
           U32_AT(g + 0x22313 + p * 1423) == 1 && s->width && s->width <= N && s->height && s->height <= N &&
           GLOBAL(0x5199d8) == (U32)AT(0x40ad40) && !GLOBAL(0x545140) && !GLOBAL(0x52698c) &&
           !GLOBAL(0x526990) && !GLOBAL(0x596f48) && !GLOBAL(0x5202f8) && !GLOBAL(0x5202fc);
}

static int current(State *s, U32 id)
{
    U8 *a;
    int x, y, i;
    if (id >= SLOTS) return 0;
    a = STACK(id);
    x = U16_AT(a);
    y = U16_AT(a + 2);
    if (a[4] != s->player || !IN(x, y) || OCC(CELL(x, y)) != id) return 0;
    for (i = 0; i < 10; ++i) {
        U16 kind = U16_AT(a + 6 + 31 * i);
        if (kind == NONE) return i > 0;
        if (kind > 40) return 0;
    }
    return 1;
}

static int selection(State *s, int toggle)
{
    U32 id = GLOBAL(0x511b58);
    int i;
    if (s->busy || !ready(s) || !current(s, id)) return 0;
    if (U16_AT(STACK(id) + 37) != NONE) {
        for (i = 0; i < 10; ++i)
            if (GLOBAL(0x526f78 + 4 * i)) return 0;
    }
    if (QUEUE(STACK(id))) {
        OFF(s, id);
        return 3;
    }
    if (s->owner[id] == s->player + 1) {
        if (!toggle) return 2;
        OFF(s, id);
        return 1;
    }
    if (!toggle) return 1;
    s->reason[id] = 0;
    s->owner[id] = (U8)(s->player + 1);
    return 2;
}

/* Fog bits are X-major. The map accepts a foreign, non-hidden army on
 * directly explored cells AND in the neighboring partial silhouettes.
 * Consult occupancy only inside this player-visible region. */
static int sight(State *s, int before)
{
    int x, y, i, j;
    U8 *fog = s->game + 0x22331 + s->player * 1423;
    if (before) clear(s->contacts, sizeof(s->contacts));
    for (x = 0; x < (int)s->width; ++x)
        for (y = 0; y < (int)s->height; ++y)
            s->known[CELL(x, y)] = (U8)((fog[13 * x + y / 8] >> (y & 7)) & 1);
    for (x = 0; x < (int)s->width; ++x) {
        for (y = 0; y < (int)s->height; ++y) {
            U16 id;
            if (!s->known[CELL(x, y)]) continue;
            for (i = x - 1; i <= x + 1; ++i)
                for (j = y - 1; j <= y + 1; ++j) {
                    if (!IN(i, j)) continue;
                    id = OCC(CELL(i, j));
                    if (id >= SLOTS || s->contacts[id]) continue;
                    if (!invoke(AT(0x408200), i, j, 0, 0)) continue;
                    if (!before) return 1;
                    s->contacts[id] = 1;
                }
        }
    }
    return 0;
}

/* An indexed min-heap has at most one entry per known tile. The distance,
 * then tile number, orders both insertion and removal deterministically. */
static int lower(State *s, int a, int b)
{
    return s->distance[a] < s->distance[b] || (s->distance[a] == s->distance[b] && a < b);
}

static void put(State *s, int i, U16 k)
{
    s->heap[i] = k;
    s->index[k] = (U16)i;
}

static void decrease(State *s, U16 k)
{
    int n = s->index[k];
    if (!n) n = ++s->count;
    while (n > 1 && lower(s, k, s->heap[n / 2])) {
        put(s, n, s->heap[n / 2]);
        n /= 2;
    }
    put(s, n, k);
}

static U16 take(State *s)
{
    int i = 1, child;
    U16 top = s->heap[1], end = s->heap[s->count--];
    while (2 * i <= s->count) {
        child = 2 * i;
        if (child < s->count && lower(s, s->heap[child + 1], s->heap[child])) ++child;
        if (!lower(s, s->heap[child], end)) break;
        put(s, i, s->heap[child]);
        i = child;
    }
    if (s->count) put(s, i, end);
    s->index[top] = 0;
    return top;
}

/* Approximate only disclosure gain. 40F900, including propagation, remains
 * exclusively the game's responsibility. The two upper bounds are open. */
static int gain(State *s, int x, int y, int radius)
{
    int i, j, frontier = 0, count = 0;
    for (i = -radius; i < radius; ++i)
        for (j = -radius; j < radius; ++j) {
            if (!IN(x + i, y + j) || s->known[CELL(x + i, y + j)]) continue;
            if (i * i + j * j <= 2) frontier = 1;
            if (i * i + j * j <= radius * radius) ++count;
        }
    return frontier ? count : 0;
}

static U16 cost(State *s, U8 *a, U8 *profile, int x, int y)
{
    U16 id = OCC(CELL(x, y));
    int px = (int)U32_AT(s->game + 0x8f286), py = (int)U32_AT(s->game + 0x8f28a);
    if (id != NONE && (id >= SLOTS || STACK(id)[4] == a[4] || !STACK(id)[720])) return 0;
    if (px >= 0 && py >= 0 && (U32)(x - px) <= 1 && (U32)(y - py) <= 1) return 0;
    return (U8)invoke(AT(0x413f50), (U32)a, (U32)profile, x, y);
}

/* Find a useful frontier with an affordable first step. Prefer gain only
 * within one point of the cheapest destination. No speculative order calls. */
static U16 next_step(State *s, U8 *a, U32 budget)
{
    U8 profile[96];
    U32 cheapest = INF, candidate;
    int i, j, k, x, y, g, best_gain = 0;
    U16 origin = (U16)CELL(U16_AT(a), U16_AT(a + 2)), best = NONE;
    int radius = (int)CALL(0x40f8b0, a);
    if (radius < 1 || radius > N || !s->known[origin]) return NONE;
    invoke(AT(0x413920), (U32)profile, (U32)a, 0, 0);
    for (k = 0; k < CELLS; ++k) {
        s->distance[k] = INF;
        s->index[k] = 0;
        s->costs[k] = NONE;
    }
    s->count = 0;
    s->distance[origin] = 0;
    decrease(s, origin);
    while (s->count) {
        k = take(s);
        if (s->distance[k] > cheapest + 1) break;
        x = k / N;
        y = k % N;
        if (k != origin && (g = gain(s, x, y, radius)) != 0) {
            if (cheapest == INF) cheapest = s->distance[k];
            if (g > best_gain) {
                best = s->first[k];
                best_gain = g;
            }
        }
        for (i = x - 1; i <= x + 1; ++i)
            for (j = y - 1; j <= y + 1; ++j) {
                U16 t, c;
                if (!IN(i, j)) continue;
                t = (U16)CELL(i, j);
                if (!s->known[t] || s->distance[t] <= s->distance[k]) continue;
                if (k == origin && s->excluded[t]) continue;
                c = s->costs[t];
                if (c == NONE) s->costs[t] = c = cost(s, a, profile, i, j);
                if (!c) continue;
                if (i != x && j != y) c = (U16)(23 * c / 16);
                candidate = s->distance[k] + c;
                if (candidate >= s->distance[t] || (k == origin && candidate > budget)) continue;
                s->distance[t] = candidate;
                s->first[t] = k == origin ? t : s->first[k];
                decrease(s, t);
            }
    }
    return best;
}

static void stop(State *s, U8 reason)
{
    if (s->actor < SLOTS && s->owner[s->actor]) {
        OFF(s, s->actor);
        s->reason[s->actor] = reason;
        ++s->stops;
    }
}

/* Only an order returned by the human planner can reach the executor. A
 * diagonal or bridge request may expand into a detour. Reject it in full.
 * Never truncate a manual route or synthesize the cost of a paid step. */
static int order(State *s, U8 *a, int to, U32 budget)
{
    int x = U16_AT(a), y = U16_AT(a + 2), nx = to / N, ny = to % N;
    U32 *path = plan(AT(0x4147a0), s->actor, x, y, nx, ny);
    U32 waypoint, charge;
    if (!path) return 0;
    waypoint = path[0] == 1 ? path[1] : 0;
    CALL(0x461c70, path);
    if (!ready(s) || !current(s, s->actor) || !s->owner[s->actor] || QUEUE(a) || U16_AT(a) != x ||
        U16_AT(a + 2) != y)
        return -1;
    charge = waypoint >> 16;
    if (!charge || charge > budget || (U8)waypoint != nx || (U8)(waypoint >> 8) != ny) return 0;
    /* Same active prefix as the game's one-tile directional command. The
     * other 99 slots are inactive and may contain private heap padding. */
    U32_AT(a + 320) = waypoint;
    QUEUE(a) = 1;
    if (!CALL(0x411f60, s->actor)) {
        QUEUE(a) = 0;
        return 0;
    }
    invoke(AT(0x410330), s->actor, 1, 0, 0);
    /* A dialog may own the screen on return. Discard only the same army's
     * unconsumed scout order, even while the normal controls are blocked. */
    if ((U32)s->game != GLOBAL(0x5202e4) || !current(s, s->actor) || STACK(s->actor) != a) return -1;
    if (QUEUE(a) == 1 && U32_AT(a + 320) == waypoint) QUEUE(a) = 0;
    if (!ready(s) || !s->owner[s->actor] || QUEUE(a) || U16_AT(a) != nx || U16_AT(a + 2) != ny ||
        CALL(0x410010, a) != budget - charge)
        return -1;
    ++s->moves;
    if (sight(s, 0)) {
        stop(s, ENEMY_SEEN);
        return -1;
    }
    return 1;
}

static void explore(State *s)
{
    U32 id = s->actor, budget;
    U8 *a = STACK(id);
    int result;
    U16 to;
    if (!current(s, id) || QUEUE(a)) {
        stop(s, 0);
        return;
    }
    clear(s->excluded, sizeof(s->excluded));
    while (s->owner[id] && ready(s)) {
        budget = CALL(0x410010, a);
        if (!budget || budget > 255) break;
        sight(s, 1);
        s->excluded[CELL(U16_AT(a), U16_AT(a + 2))] = 1;
        to = next_step(s, a, budget);
        if (to == NONE) break;
        result = order(s, a, to, budget);
        if (result < 0) {
            stop(s, 0);
            break;
        }
        /* Every iteration spends points or eliminates one first step. */
        s->excluded[to] = 1;
    }
}

static void turn(State *s)
{
    U32 i, stamp;
    if (!ready(s) || s->busy) return;
    stamp = 1 + U16_AT(s->game + 0x222f6);
    if (s->day[s->player] == stamp) return;
    s->day[s->player] = stamp;
    s->busy = 1;
    ++s->passes;
    for (i = 0; i < SLOTS; ++i) {
        if (s->owner[i] != s->player + 1) continue;
        if (!ready(s) || 1u + U16_AT(s->game + 0x222f6) != stamp) break;
        s->actor = i;
        explore(s);
    }
    s->actor = NONE;
    s->busy = 0;
}

/* Invoked only by the checked call sites in map_autoscout.py. A replacement
 * map can reuse the same allocation. Successful load has its own event. */
enum { STATUS, TOGGLE, TURN, RESET, INVALIDATE, POINTER, EXECUTE, BEFORE, AFTER, TRAP, HINT };

int dispatch(State *s, U8 *image, U32 event, U32 arg)
{
    U8 *g;
    s->image = image;
    g = (U8 *)GLOBAL(0x5202e4);
    if (event == RESET || (!s->busy && (event <= TURN || event == HINT) && s->game != g)) {
        clear(s->owner, sizeof(s->owner));
        clear(s->reason, sizeof(s->reason));
        clear(s->day, sizeof(s->day));
        s->game = g;
        s->actor = NONE;
        s->busy = 0;
        s->moves = s->stops = s->passes = 0;
        if (event == RESET) return 0;
    }
    if (!g) return 0;
    if (event == INVALIDATE || event == POINTER || event == EXECUTE) {
        if (event == POINTER) {
            U32 delta = arg - (U32)(g + 0x23ee6);
            if (delta >= SLOTS * 725 || delta % 725) return 0;
            arg = delta / 725;
        }
        if (arg < SLOTS && (s->owner[arg] || s->reason[arg])) {
            if (event == EXECUTE && ((s->busy && arg == s->actor) || !QUEUE(g + 0x23ee6 + arg * 725)))
                return 0;
            OFF(s, arg);
        }
        return 0;
    }
    if (s->busy) {
        if (event >= BEFORE && event <= TRAP && s->actor < SLOTS && s->game == g) {
            /* The game can expose an ambusher before paying for the move.
             * Leave its trap check and normal zero-queue cleanup intact. */
            if (arg || (event == BEFORE && sight(s, 0))) {
                if (event == BEFORE && QUEUE(STACK(s->actor)) == 1) QUEUE(STACK(s->actor)) = 0;
                stop(s, event == TRAP ? TRAP_TRIGGERED : ENEMY_SEEN);
            }
        }
        return 0;
    }
    if (event <= TURN || event == HINT) {
        s->game = g;
        s->width = U32_AT(g + 0x222e0);
        s->height = U32_AT(g + 0x222e4);
        s->player = GLOBAL(0x5202ec);
        if (event == TURN)
            turn(s);
        else {
            int mode = selection(s, event == TOGGLE);
            if (event == HINT && mode == 1) {
                U32 id = GLOBAL(0x511b58);
                int units = 1;
                if (s->reason[id]) return s->reason[id];
                /* The whole army was validated by selection. Extra start
                 * captions for 2..10 units follow the stop messages. */
                while (units < 10 && U16_AT(STACK(id) + 6 + 31 * units) != NONE) ++units;
                if (units > 1) return TRAP_TRIGGERED + units - 1;
            }
            return mode;
        }
    }
    return 0;
}
