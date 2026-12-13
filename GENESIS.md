<div align="center">

# Genesis

## 解 · KAI: the genjutsu breaker

*Every illusion is built from what you already believe. That is why it holds.*

</div>

---

## The illusion

There is a kind of technique that does no damage at first. It doesn't strike you. It shows you a world, and you agree with it.

AI-generated code works the same way. It arrives fluent and confident, named the way you would have named it. The tests pass, the reviewer nods and the diff looks like every other diff that turned out fine. Nothing in what you see is false, but what you see isn't everything that's true.

That is the genjutsu of correctness. It doesn't need to fool the machine, only you. It works best when you have no idea you're inside it.

> *A passing test is the illusion agreeing with itself.*

The query returns the right rows for every tenant you thought to try. The method handles every input in the fixture. The policy allows what it should allow on the one request you wrote. Inside the illusion, everything checks out.

## The release

In the old stories, a genjutsu is broken with a single seal and a single word:

# 解

***Kai.*** *Release.*

You stop the flow that holds the illusion together, and the world behind it comes back.

This project takes its name from that seal. KAI doesn't argue with the illusion or ask whether the code looks right. It disrupts the flow by turning the claim into logic. If the logic holds, the code is correct. If it doesn't, the illusion cracks and you can see the seam: one concrete input that breaks it.

> *Do not ask whether the code looks correct. Ask what it would take to make it fail, and then look.*

## Why the breaker must be someone else

An illusion is hard to break from the inside, because the eyes you'd break it with were given to you by the illusion.

A model that writes code and then grades its own code is still inside its own technique. So is a test suite written by the same hand, from the same assumptions. That is why KAI stands apart:

**AI generates. KAI verifies.**

The caster and the breaker are never the same. KAI doesn't trust the generator, the author of the tests or even itself. Each run happens in a fresh sandbox with no network and a toolchain sealed by digest. Every counterexample is replayed independently before it is reported. Even the breaker has to show its work.

> *You cannot break an illusion from inside it with the eyes it gave you.*

## What the seal reveals

When the illusion breaks, KAI tells you only what it saw, and nothing it didn't.

| Verdict | What the release shows |
|---|---|
| `PROVEN` | There was no illusion. The property holds for every input within the stated scope. |
| `VIOLATED` | The seam is visible: one concrete, validated input where the code betrays its specification. |
| `CHECKED_INSTANCE` | This one configuration, plan or policy input is real and checked. KAI makes no claim beyond it. |
| `INCONCLUSIVE` | KAI looked and couldn't see through this one, and it says so. |
| `UNSUPPORTED` | The input is outside what KAI knows how to see, so it declines instead of casting an illusion of its own. |

The last two matter most. A verifier that always has an answer is just another genjutsu. A reported `PROVEN` that wasn't earned would be KAI casting the very illusion it exists to break. So KAI fails closed.

> *Knowing where your sight ends is also a kind of sight.*

## The creed

> Every illusion is built from what you already believe.
>
> A passing test is the illusion agreeing with itself.
>
> Correct is not what you accept. It is what survives being questioned.
>
> The caster cannot be the one who breaks the spell.
>
> Show the seam, or say you could not find it. Never pretend there was none.
>
> Knowing where your sight ends is also a kind of sight.

---

<div align="center">

*Break the illusion of correctness.*

**解**

</div>

<sub>KAI's name and this page are inspired by genjutsu and its release, *kai* (解), in Masashi Kishimoto's *Naruto*, and by how Itachi Uchiha speaks about perception, belief and truth. The lines on this page were written for KAI; they are not quotations.</sub>
