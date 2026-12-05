# Presentation script

The words of the recorded presentation. The intro and outro are read on camera from `present.html`; the demo
voice-over is read on camera over the recorded demo, from a read-along copy of it.

## Introduction (under 5 minutes)

### I01 · Title · look at the camera  (slide: `title`)

Hi, this is Mohit Pal Singh, from Group 2. My project is the Autonomous Embedded Debug Agent. I built it for Large Language Model Engineering, AAI-530-01, in the Master of Science in Applied Artificial Intelligence program at the University of San Diego.

### I02 · The problem  (slide: `problem`)

If you've worked on embedded Linux, you know this moment. You flash a new image, and the board that worked yesterday won't boot. All you've got is the serial log, a thousand lines of it. Fixing that by hand can eat an afternoon. A language model reads that log in seconds. But it can also make things up. And on real hardware, a confident wrong fix costs you.

### I03 · What I wanted  (slide: `goal`)

So I wanted an agent that does that whole loop, but carefully. It has to show its evidence. It has to ask me before it changes anything. And it has to prove the fix with a fresh boot, not with its own opinion.

### I04 · The architecture  (slide: `arch0`)

Here's the architecture, the same diagram that opens my report. The top row works out what went wrong, in seconds. The bottom row fixes it and proves it, and that takes minutes. The letters follow the data, from A to L.

### I05 · Inputs  (slide: `arch1`)

It starts with me. I give it the log, a short profile of the board, and the branch to work on.

### I06 · Observe and route  (slide: `arch2`)

The first two steps are plain code. It cleans up the log, numbers the lines just like grep, and pulls out the errors. A healthy boot stops right here. Otherwise it picks a model. One kind of error stays on my laptop, two or more go to the cloud. And with the privacy flag, nothing leaves the laptop.

### I07 · Triage  (slide: `arch3`)

Then a model reads it. That's Llama 3.1 8B locally, or Claude Sonnet 5.5 in the cloud. The prompt makes it answer in strict JSON: the fault, and the lines that prove it.

### I08 · Check  (slide: `arch4`)

And here's the part I care about most. Code checks every quoted line against the real log. My first prompt got the fault right, but made up three out of four line numbers. One revision, with a worked example, took that from 26 percent to 100.

### I09 · Fix  (slide: `arch5`)

The fix step reads our Yocto source and asks the cloud model for exact edits. Fix the cause, don't just switch off the service. And if it's not in the source, say so.

### I10 · Gate  (slide: `arch6`)

Then comes the gate. The agent tells me what it thinks is wrong, what we should see if it's right, and how to undo it. And I say yes or no. Twice.

### I11 · Act  (slide: `arch7`)

Then the patch goes on a new branch, and the board's own scripts build it, flash it and boot it.

### I12 · Verify  (slide: `arch8`)

And verify is plain rules, no model. The good messages have to show up and the old failure has to be gone. If not, the known-good image goes straight back.

### I13 · The lab  (slide: `lab`)

Here's the lab. The agent runs on my MacBook. A ThinkPad does the Yocto builds, from a small layer I wrote, with one good branch and five real bugs. And two boards: QEMU, and a real Raspberry Pi 3B+.

### I14 · How I tested it  (slide: `tested`)

I tested it three ways. Seventeen made-up logs, ten of them built to fool pattern matching. Ten real boot logs. And real fixes, built, flashed and booted. To be upfront, though, I planted these faults myself, in one lab, so the numbers are small.

### I15 · The demo  (slide: `demoplan`)

In the demo you'll see it twice. On QEMU, it runs the whole loop and only stops for my two yeses. On the Pi, it just proposes. I do the hands-on part, and it checks the next boot.

### I16 · GitHub  (slide: `github`)

Everything's on GitHub, at this link. Now, let's see it in action.

## Demo voice-over

Said over the recorded demo: first QEMU (Q), then the Raspberry Pi (P).

**Q00.** Okay, let's start with the whole loop, on QEMU.

**Q01.** This is what the agent gets. A real serial log from our Yocto image, about nine hundred lines. Somewhere in there, the modem service can't find its config file. And right after that, the telematics gateway fails too, because it needs the modem.

**Q02.** I give the agent three things. The log. A profile of the board, so it knows where the source lives and which scripts build, flash and boot it. And the branch to work on.

**Q03.** First, triage. There's only one kind of error here, so it stays on the local model, right here on my laptop. Nothing leaves the machine. About fifteen seconds later, we've got a verdict. A failed unit.

**Q04.** And every claim points back to a line in the log. Line 627 is the error we just saw. The checker confirms all five quotes are real, word for word. And the simple pattern check agrees.

**Q05.** Now for the fix. The agent reads our Yocto layer on the build machine, and the cloud model suggests exact edits. Find this text, replace it with that. Then the agent checks every edit against the real file, builds a patch, and makes sure it applies cleanly.

**Q06.** And before anything changes, it stops at the gate. Changing source is the risky part, so it has to explain itself. What's wrong, what it expects to see, what would prove it wrong, the exact command, and how to undo it.

**Q07.** So what does it think? The recipe never installs the config file, so the patch adds that install line. It also adds the file to the package list, which it didn't need to, because Yocto packages that folder anyway. Harmless. But that's exactly what a reviewer should catch, and it's why a person signs off on every change.

**Q08.** Looks good to me. Approved.

**Q09.** It goes on a new branch, never the main source, and BitBake rebuilds the image. That's about a minute and a half, sped up here.

**Q10.** Then a second yes, before we flash. On QEMU, flashing just means loading the new image into the emulator. And the last good image is kept, just in case.

**Q11.** Now the new image boots, and the agent records everything on the console. That's three and a half minutes, sped up.

**Q12.** And this is the part I really like. We don't ask a model whether it worked. We check with plain rules. The service's own success messages have to show up. The failures have to be gone, and so does every line of the original evidence. All seven checks pass.

**Q13.** So, it's fixed, and proven by a fresh boot. About five and a half minutes, for around two cents. If any check had failed, the agent would have put the good image back. And across all five QEMU faults, it fixed four, and correctly refused the fifth. I'll come back to that one.

**P00.** Now, the same agent on real hardware. A Raspberry Pi.

**P01.** Here's the board. A Raspberry Pi 3B+, with a 3.3-volt serial cable on three pins. Ground, transmit and receive. The other end goes into the build machine, which records everything the board prints.

**P02.** The build machine listens on the Pi's serial port while I power it on. The SD card has an image built from our log-shipper bug branch.

**P03.** First, the bootloader. See this line? 948 megabytes of RAM. Remember that, it matters later.

**P04.** Then the kernel and systemd come up. And real hardware is noisy. USB devices showing up, no network cable, and a clock that thinks it's 2025.

**P05.** And there's our failure. About ten seconds in, the kernel runs out of memory and kills the log shipper, which had grabbed around 850 megabytes.

**P06.** Everything else keeps running. Which is exactly why a bug like this is so easy to miss.

**P07.** Same agent, no code changes. Just a different log, and the Pi's profile.

**P08.** This time there are two kinds of error. The kill, and the service failure it caused. So the router sends it to the cloud model. And the answer is out of memory, with six citations, all checked against the log.

**P09.** It also noticed something you only get on real hardware. The journal replays the same out-of-memory report about five seconds later. And the agent counted it once, not twice.

**P10.** Then the fix agent finds the cause, in a config file. A two-gigabyte upload buffer, on a board with 948 megabytes of RAM. That's the number from the bootloader. It suggests 64 megabytes, and it says how the next boot will prove it. The buffer reaches 64 of 64, with no out-of-memory errors.

**P11.** But look at the gate. Proposal only. This is a physical board, so applying, building and flashing are up to a person.

**P12.** And that person is me. I copy the patch to the build machine, and apply it on a new branch, exactly as proposed, in one commit.

**P13.** BitBake only rebuilds what changed. The log shipper, and the image. About a minute and a half, sped up.

**P14.** Then the card comes out of the Pi and goes into a card reader. Before I write anything, I list the disks. The 30-gigabyte card shows up as removable. The one-terabyte system disk doesn't.

**P15.** And the flash script checks again. It won't touch an NVMe disk, a partition, anything that isn't removable, or anything over 256 gigabytes. It shows me what's on the card, and won't erase a thing until I type the device name.

**P16.** It only writes the blocks the image actually uses. 135 megabytes, in about seven seconds.

**P17.** Card back in the Pi, and it boots the fixed image.

**P18.** Same board, same kernel, same services. Last time, the memory kill came ten seconds in. This time? Nothing.

**P19.** The log shipper's alive, uploading a batch every minute. And GNSS and the gateway carry on, just like before.

**P20.** Back on the laptop, I copy the new boot log, and ask the agent to check it against three things. The failing boot, the fix's own predictions, and a healthy boot of this same board.

**P21.** Same rules as before. The buffer has to reach 64 of 64 megabytes and say it's ready. The board has to reach a login prompt. No out-of-memory lines, no killed service, and all seven lines of the original failure gone. And the pattern scan finds no failures at all in the new boot.

**P22.** So that's fixed, and proven by a fresh boot, on real hardware. The agent found the problem and proposed the fix. I did the part you can't undo. And the proof came from the board itself.

## Results and close

### O01 · How it did  (slide: `results`)

So, how did it do overall? On ten real boot logs, from QEMU and the Pi, it got the diagnosis right every time, on both models. That's 64 runs out of 64. In the full loop, it fixed four of the five QEMU faults and proved each one with a fresh boot. The fifth was a missing disk, which isn't in the source at all. It refused, and explained why. That was the right call. I should be fair, though. On those real logs, a simple pattern matcher got everything right too. The models really earned their place on the harder logs. There, the pattern matcher got one out of ten, the local model seven, and the cloud model all ten.

### O02 · Limitations  (slide: `limits`)

And it's not perfect. Passing every check doesn't always mean it found the best fix. On the GNSS fault, it changed a check in the code so a bad setting falls back to a safe default, instead of fixing the setting. The board booted, every rule passed, and the bad config is still sitting there. It also adds an edit it didn't need now and then. And my test set is small. Faults I planted, in one lab.

### O03 · Responsible use  (slide: `responsible`)

That's exactly why a person stays in charge. Nothing in the source changes without my yes, and on real hardware the agent only suggests. Every claim gets checked against the actual log. With the privacy flag, logs never leave the laptop. And every run is recorded, so you can always see what it did, and why.

### O04 · What's next · thank you  (slide: `next`)

What's next? Real logs from the field, instead of ones I planted. A second model whose only job is to push back on each answer. Smarter routing. And more boards, with power control, so real hardware can close the loop too. Thanks so much for watching. Everything's on GitHub, at the link on screen.
