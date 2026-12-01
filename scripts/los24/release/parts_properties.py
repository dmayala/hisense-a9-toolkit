"""Expose only A9Parts' two immutable E Ink capability properties.

The broad a9ml_prop remains vendor-internal. This separate public property
type follows vendor_public_prop and grants file reads, never app writes.
"""
PROPERTIES = {
    'ro.vendor.a9ml.eink.dyn_refresh': 'bool',
    'ro.vendor.a9ml.eink.dyn_fast': 'string',
}
TYPE = 'a9ml_eink_capability_prop'
CIL = '''; A9Parts reads immutable E Ink capabilities, not internal runtime state.
(type a9ml_eink_capability_prop)
(roletype object_r a9ml_eink_capability_prop)
(typeattributeset property_type (a9ml_eink_capability_prop))
(typeattributeset vendor_property_type (a9ml_eink_capability_prop))
(typeattributeset vendor_public_property_type (a9ml_eink_capability_prop))
(allow platform_app_202504 a9ml_eink_capability_prop (file (read open getattr map)))
(allow a9ml_domain a9ml_eink_capability_prop (file (read open getattr map)))
(allow a9ml_prop_reader a9ml_eink_capability_prop (file (read open getattr map)))
(allow vendor_init_202504 a9ml_eink_capability_prop (file (read open getattr map)))
(allow vendor_init_202504 a9ml_eink_capability_prop (property_service (set)))
'''
CONTEXTS = ''.join(f'{key} u:object_r:{TYPE}:s0 exact {kind}\n'
                   for key, kind in PROPERTIES.items())


def render(contexts, cil):
    for key in PROPERTIES:
        existing = [line for line in contexts.splitlines()
                    if line.split() and line.split()[0] == key]
        expected = next(line for line in CONTEXTS.splitlines() if line.startswith(key+' '))
        if existing and existing != [expected]:
            raise ValueError('conflicting E Ink capability label: '+key)
        if not existing:
            contexts = contexts.rstrip()+'\n'+expected+'\n'
    if f'(type {TYPE})' not in cil:
        cil = cil.rstrip()+'\n'+CIL
    elif CIL not in cil:
        raise ValueError('conflicting E Ink capability policy')
    return contexts, cil


def verify(contexts, cil):
    if render(contexts, cil) != (contexts, cil):
        raise ValueError('final vendor lacks A9Parts capability labels/policy')
