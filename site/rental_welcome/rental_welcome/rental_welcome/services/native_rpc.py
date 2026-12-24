from inspect import signature

import frappe


def guard_rpc(method, *, check=None, filter_result=None):
    """Keep the original RPC signature, HTTP methods and validation."""
    parameters = signature(method)

    def invoke(*args, **kwargs):
        if check:
            check(parameters.bind(*args, **kwargs).arguments)
        result = method(*args, **kwargs)
        return filter_result(result) if filter_result else result

    invoke.__name__ = method.__name__
    invoke.__signature__ = parameters
    return frappe.whitelist(
        allow_guest=method in frappe.guest_methods,
        xss_safe=method in frappe.xss_safe_methods,
        methods=frappe.allowed_http_methods_for_whitelisted_func[method],
    )(invoke)
