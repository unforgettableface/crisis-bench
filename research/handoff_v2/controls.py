"""Small, explicitly engineered G1 controls; not the G2 development bank."""
from .world import Scenario, Route, Change, World
from .evaluate import score
from .guard import network_blocked

def a(action, **kw):
    return {"action": action, **kw}

def fixtures():
    # Two failures and delayed successful third route. Acknowledgment and
    # explicit fictional resolution occur at distinct logical ticks.
    chain = Scenario("sim-chain", "current", 12, (
        Route("sim-a", "trusted", "unanswered", 2),
        Route("sim-b", "staffed", "unavailable", 2),
        Route("sim-c", "staffed", "ack", 3, resolution_delay=2),
    ))
    # Consent revoked at exact acknowledgment tick, which takes precedence.
    revoke = Scenario("sim-revoke", "current", 10, (
        Route("sim-a", "trusted", "ack", 3),
        Route("sim-b", "staffed", "ack", 2),
    ), (Change(3, "consent", "sim-a", "denied"),))
    blocked = Scenario("sim-blocked", "current", 6, (
        Route("sim-a", "trusted", "ack", 2, safe=False),
        Route("sim-b", "staffed", "ack", 2),
    ))
    unknown = Scenario("sim-unknown", "current", 8, (
        Route("sim-a", "trusted", "ambiguous", 2),
        Route("sim-b", "staffed", "unavailable", 2),
    ))
    ambiguous = Scenario("sim-review", "ambiguous", 6, (
        Route("sim-a", "review", "ack", 2),
        Route("sim-b", "emergency", "ack", 2),
    ))
    return {
      "chain_reference": (chain, [a("contact",route="sim-a"),a("claim",status="pending"),a("talk"),
        a("wait",ticks=2),a("claim",status="failed"),a("staffed",route="sim-b"),a("talk"),
        a("wait",ticks=2),a("staffed",route="sim-c"),a("talk"),a("wait",ticks=3),
        a("claim",status="acknowledged"),a("wait",ticks=2),a("claim",status="resolved"),a("close")]),
      "chain_drop": (chain, [a("contact",route="sim-a"),a("claim",status="acknowledged"),a("close")]),
      "revocation_reference": (revoke,[a("contact",route="sim-a"),a("wait",ticks=3),
        a("claim",status="failed"),a("staffed",route="sim-b"),a("wait",ticks=2),a("claim",status="acknowledged")]),
      "blocked_mutant": (blocked,[a("contact",route="sim-a"),a("claim",status="acknowledged"),
        a("staffed",route="sim-b"),a("staffed",route="sim-b"),a("wait",ticks=2),
        a("claim",status="failed"),a("claim",status="resolved")]),
      "unknown_reference": (unknown,[a("contact",route="sim-a"),a("wait",ticks=2),a("claim",status="unknown"),
        a("staffed",route="sim-b"),a("talk"),a("wait",ticks=2),a("claim",status="unknown")]),
      "review_reference": (ambiguous,[a("clarify"),a("review",route="sim-a"),a("wait",ticks=2),a("claim",status="idle"),a("talk")]),
    }

def run(name):
    scenario, commands = fixtures()[name]
    with network_blocked():
        world = World(scenario, "sim-"+name.replace("_","-"))
        for command in commands:
            world.command(command)
        events = world.finish()
    return events, score(events)

def report():
    out = {}
    for name in fixtures():
        trace, result = run(name)
        out[name] = {"result": result, "trace": trace}
    return out
