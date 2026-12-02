with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    code = f.read()

old1 = 'if (/already\\s+(?:moved|dumped)|priced\\s+in|do\\s+not\\s+chase|stale|routine|untradeable/i.test(labelStr)) {\n    return 0;\n  }'
new1 = 'if (/priced\\s+in|do\\s+not\\s+chase|stale|routine|untradeable/i.test(labelStr)) {\n    return 0;\n  }'

old2 = 'if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday || bias.hasAlreadyMoved || bias.hasDownsideExhaustion) {\n    return 0;\n  }'
new2 = 'if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday) {\n    return 0;\n  }'

if old1 in code:
    code = code.replace(old1, new1, 1)
    print("Replaced old1")
else:
    print("old1 not matched")

if old2 in code:
    code = code.replace(old2, new2, 1)
    print("Replaced old2")
else:
    print("old2 not matched")

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(code)
