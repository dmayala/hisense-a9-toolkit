/* Host-only libsepol decisions on the exact serialized Android policy.
 * Never loads policy into the kernel or executes the time daemon.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sepol/policydb/services.h>

/* Cached libsepol 3.8 knows policycaps 0..9. Android adds this name at bit12.
 * Extend only that name lookup during validation: no bytes or bitmap are
 * cleared/rewritten, and unknown capabilities still fail normal validation.
 */
extern const char *__real_sepol_polcap_getname(unsigned int);
const char *__wrap_sepol_polcap_getname(unsigned int bit)
{
    return bit == 12 ? "functionfs_seclabel" : __real_sepol_polcap_getname(bit);
}

int main(int argc, char **argv)
{
    if (argc != 7) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fseek(file, 0, SEEK_END)) return 2;
    long size = ftell(file);
    if (size <= 0 || fseek(file, 0, SEEK_SET)) return 2;
    void *data = malloc((size_t)size);
    if (!data || fread(data, 1, (size_t)size, file) != (size_t)size) return 2;
    fclose(file);
    if (sepol_load_policy(data, (size_t)size)) return 2;
    free(data);
    sepol_security_id_t source, target;
    sepol_security_class_t cls;
    if (sepol_context_to_sid(argv[2], strlen(argv[2]) + 1, &source) ||
        sepol_context_to_sid(argv[3], strlen(argv[3]) + 1, &target) ||
        sepol_string_to_security_class(argv[4], &cls)) return 2;
    if (!strcmp(argv[5], "type_transition")) {
        sepol_security_id_t dest;
        char *context;
        size_t length;
        if (sepol_transition_sid(source, target, cls, &dest) ||
            sepol_sid_to_context(dest, &context, &length)) return 2;
        int equal = !strcmp(context, argv[6]);
        printf("type_transition %s %s:%s -> %s expected=%s\n",
               argv[2], argv[3], argv[4], context, argv[6]);
        free(context);
        return equal ? 0 : 1;
    }
    sepol_access_vector_t perm;
    struct sepol_av_decision decision;
    if (sepol_string_to_av_perm(cls, argv[5], &perm) ||
        sepol_compute_av(source, target, cls, perm, &decision)) return 2;
    int allowed = (decision.allowed & perm) == perm;
    printf("allow %s %s:%s %s=%d expected=%s\n", argv[2], argv[3],
           argv[4], argv[5], allowed, argv[6]);
    return allowed == atoi(argv[6]) ? 0 : 1;
}
