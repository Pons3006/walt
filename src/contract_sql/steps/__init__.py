"""The nine steps. Each module builds one Step that declares what it needs and provides;
the pass runner orders them, so this tuple's order does not matter.

    read      upgrade old forms, check each field's shape      socket: upgraders, extensions
    resolve   names to catalog objects                         socket: catalog adapters, measure kinds
    check     meaning rules across fields                      socket: extensions
    lower     extensions to building blocks                    socket: extensions
    protect   add access rules the form cannot remove          socket: policies
    rewrite   cheaper plans with the same answer               socket: rewrite rules
    verify    types, grain, and every policy still present     the core checker
    adapt     the plan rewritten for one database              socket: dialects, strategies
    spell     the adapted plan printed as SQL                  socket: dialect printers
"""

from . import adapt, check, lower, protect, read, resolve, rewrite, spell, verify

STEPS = (read.step, resolve.step, check.step, lower.step, protect.step, rewrite.step, verify.step, adapt.step,
         spell.step)
