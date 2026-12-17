---
layout: page
title: Build
permalink: /build/
---
## Overview of the assembly procedure
{:.no_toc}

The kit of parts contains an envelope, a plastic bag, and a metal radio
case and hardware. Preparation of the case and mounting of the
receiver board will be covered in a separate document. The white
envelope has two (2) sheets of paper. One (1) labeled CAPS & L5 L6 L7.
The second sheet is labeled R, D, Q. The first contains all of the small
fixed capacitors. The larger electrolytic capacitors and the trimmer
capacitor are in the plastic bag. L5, L6, and L7 refer to the three (3)
small toroids that the corresponding inductors will be wound on. The
second sheet has the fixed resistors, diodes and transistors. The R, D, Q
refers to these components. All of the other parts are in the plastic
bag. Be careful opening the plastic bag. There are small parts that are
easy to lose. The “ball of scotch tape” is the DIP integrated circuit. The
printed circuit board is either in the white envelope or the plastic bag.
Checking the parts against the parts list is a good idea to be sure you
received a complete set of parts. The parts list is Figure 11. Contact us
for replacement of any missing parts.
The order of assembly is listed on the lower left corner of the
schematic diagram, see Figure 1. I won’t repeat it here, but we do
recommend following the order of assembly. However, if you feel that
a different order is better try it and give us a report.



## Table of Contents 
{:.no_toc}
* TOC
{:toc}



## All Transformers and L5, L6, and L7
This involves winding and mounting RF transformers T1, T2, and T3 and
the audio isolation transformer T4. L5, L6, and L7 are three (3)
inductors that require winding before installation. These three (3)
inductors are 15 turns of AWG 28 magnet wire on three small toroids.
This completes the first instruction.

### A few words about working with toroids
It seems that toroids are one of the things that everyone loves to hate.
Maybe it is more like they hate to wind them. The toroid is a very
useful way to produce a high-quality inductor in a small volume.
Because the magnetic field of the inductor is confined to the closed
magnetic path of the torus, they are self-shielding, at least to a degree.
This means that the magnetic coupling between two (2) or more
inductors in the same vicinity is very low. This unintended coupling can
lead to improper operation of circuits. In general, additional
shielding is not required with toroid inductors . This is a big advantage
in compact construction. It also provides tight magnetic coupling
between windings on the same toroid which is good for a transformer’s
performance. Making the core out of a material with high permeability
provides a high inductance per turn and smaller required core cross
section area. All these are good things when you are trying to squeeze
performance into a small volume. I have directed this to emphasis the
usefulness of toroidal inductors and transformer. And now I will show
you that with a bit of coaching anyone can master the art of winding
these very useful devices.
The best way to proceed is to have a positive mindset. Winding a toroid
is more like climbing a mountain than running a sprint to the finish line.
Read and reread the instructions until you are sure you understand the
next step. That is true of every step of assembly on the project. In a
perfect world every first-time builder will have a mentor to assist along
the path. But don’t forget that we are here to help. There are no dumb
questions. Ask for help. A remote mentor is far better than no mentor
at all.
If building things such as this kit is new to you I can refer you to the construction chapter in the American Radio Relay League Handbook
for Radio Communications. Any copy can be a big help. I also refer you
to the same reference for the chapter on components so you can
identify and decode the markings of the components.
This is also a good time to remind everyone to work safely! Especially if
you are doing something or using tools, like a soldering iron, for the
first time. Again the ARRL Handbook is a good reference for this
information. Of course there are other sources for this information. A
local radio club is a good place find help and a possible mentor. Maybe
a friend will join you in the project. A PSWS sounds like a reasonable
school science project. The local library, U tube etc., and other on line
sources may be helpful in finding information. And don’t forget we are
here.
One last comment on working with this kit. That is the importance of
working slowly and methodically. Be sure you understand the next
step before you do it! Don’t hurry or work when you are tired. An
undetected error when building will cost you much more time locating
the problem when it doesn’t work because of an error that went
undetected during construction. Quality control as you go is the best
quality control.

### Winding Transformer T1
This transformer is a simple two (2) windings (bifilar) wound on a
toroidal core. The toroidal core is a small doughnut. The core is usually
made of a magnetic material.

An RF (radio frequency) transformer is no different in principle than a
power transformer that provides power to buildings and homes. It just
operates at a higher frequency and in this case at a much lower power
level. RF transformers are a common item in radio frequency circuits
schematic.
Note that the schematic refers to T1 as eight (8) turns bifilar. Bifilar
means that the two (2) wires are twisted together before they are
wound around the core. This provides tight coupling between the two
(2) windings for maximum transfer of signals through the transformer.
It also means that the two (2) windings have the same number of
turns. And best of all, you only have to wind once.

### T1 transformer Winding and Installation
That information for winding T1 is provided on the schematic diagram,
Figure one (1). This is eight (8) turns for T1. All three (3) of the RF
transformer have eight (8) turns. What may not be as obvious is the
direction of the winding around the core. This may be very important or it
may not matter at all. In this case it does matter. The direction is
important because of the way the toroid is mounted on the PC board. In
this case the cores are standing on edge to take up less surface area on
the board and use the area above the board. If the direction of the
winding is not correct, the wire leads on the transformer will not be in the
proper location for installation when the winding is complete. The
transformer is held in place on the board by the four (4) wire leads.
Now what do we mean by direction? There are only two directions:
right or left. The best way to get it correct is a drawing of the core
showing the direction of the wire progression around the core.
Sometimes with small wire and dense turns spacing it is difficult to see.
But a proper drawing, or in this case a photo, can solve this issue, see
Figure 2 on the next page.
Now at this point we need to talk about turns. The one thing about
toroids is that it is easy to know what a turn is. Every time the wire
passes through the center hole of the toroid it is a turn, period. It is
that simple. There are no fractions of turns. The turns count is very
9
important, Getting the turns count correct can be a difficult problem.
The problem can be determining that the count is correct. This is
especially true when the wire is small in diameter and there are lots of
closely spaced turns. The three RF transformers used here are only
eight (8) turns and are easy to count. In the case of the four (4)
inductors that will be wound later, it will be more of an issue to verify
the count. My rule is count twice and cut once. The idea is to be sure the count is correct before cutting off the extra wire. If I
don’t get the same count twice in a row I count again.

Now getting back to the business at hand, T1. The core is the green
colored core that is in the plastic bag. There are three for T1, T2 and
T3. There are three (3) lengths of twisted wires in the plastic bag.
These are the wires for the three (3) transformers. Note closely that
two of the wires have three (3) strands, one (1) green and one (1) red
strand. The third strand is a diff e r e n t c o l o r , b u t n o t
k n o w n a t t h e t i m e o f w r i t i n g . T h e c o l o r i s n o t
i m p o r t a n t e x c e p t t h a t i t i d e n t i f i e s t h e t h i r d w i r e . F o r
n o w w e a r e o n l y i n t e r e s t e d in the wire with two
strands. The bifilar wire. This is the bifilar (two wires twisted
together) wire for winding T1. (Note, I also refer to the wires twisted
together as a wire). Place the two (2) trifilar wires back into the plastic
bag for now. Placing the two (2), unused for now, green cores back into
the bag is also a good idea. They are easy to lose.
Now we are ready to finally start winding the transformer. However, if
you haven’t taken a look at Figure 2, do so now.
Note especially how the two turns enter and exit
the center hole. Now take the bifilar wire in your
right hand and the green core in your left hand.1
Holding the toroid between your fingers on your
left hand, with the hole pointing up and down,
poke the end of the bifilar wire (green, red wires)
up from the bottom through the hole until you
have about an inch above the core, but not much
more. Now bend the short end of the wire over so
it is now pointing radially away from the center of
the
hole. You will only need an inch to form the leads to mount the
transformer.

Next, holding the core and the short end of the wire between the
thumb and finger of your left hand, the wire in the hole should be
against the inside edge of the core. The short wire should be pointing
towards your body and on top of the core. Now bend the wire on the
bottom of the core so it comes to the right of the wire on the top of
the toroid core. The long strands of the bifilar pair should pass to the
right of the end of the wire on the top of the core. The spacing of the
top and bottom wire should be about the same as the spacing of the eight (8) turns, see Figure 3. Now bend the long end of the wire up at
the outside edge of the toroid core. The wire should be snug against
the four sides of the core. Congratulations, you have completed one
turn of transformer T1. If your toroid doesn’t match the Figures in
appearance study the core and wire to see what you may have done
incorrectly. If you have made a mistake that is ok, because you have
found it now and can correct it. One thing about winding a toroid is if
you get started correctly it is easy to just continue. And if you made a
mistake, just unwind the wire and start again. It is much easier to
correct the error at the beginning.Now, poke the end of the long wire
through the top of the core and out
the bottom. Carefully feed all of the
wire through the hole. Be careful
not to kink the wire. Also be careful
not to scrape off enamel from the
wire on a sharp edge of the core.
Snug the wire down and form the
start of the second turn. Think of
the process as more of forming the
wire in a tight square at each
corner. This is opposed to just
sticking the wire through the hole in
the core and pulling it tight. The
idea is to not drag the twisted wires
over the edges of the core any more
than necessary. This technique
becomes more important with more
wires twisted together, and/or with
thicker wires. After the second turn,
check that your core and wire look
like Figure 2. Now, proceed to add
the last six (6) turns to transformer
T1. Be sure to try and keep the
spacing between the turns as even
as possible. It is important that the
starting and ending of the winding is
in the approximant position as
Figure 3. You have wound your first
toroid. At least the first one for this
project.

The next step is to prepare the leads for mounting the transformer to
the PC board. This involves removing the enamel from the wires,
tinning the wires, and trimming them for insertion on the PC board.

### Preparing the Transformer Leads for Mounting
The first step is to trim the four wires to about one half inch beyond
the edge of the core, see Figure 4 (over page). Form the leads in
preparation for removing the enamel from the wires. My preferred way
is to scrape the enamel off the wire with a small knife, such as an
Exacto knife. Some people recommend fine sandpaper. Place a
lead on a hard smooth surface that you don’t mind scratching. I like an elevated
surface with an edge to hold the core against while you gently scrape
the wire with a smooth slow stroke from the cone to the end of the
wire. Apply only enough pressure to remove the enamel. Only stroke
in this direction. Like stroking the dog. Rotate the core to advance
around the wire as the enamel is removed. The point is to remove only
the enamel on the wire from the edge of the core to the end of the
wire.
This is so that when the transformer is
mounted on the surface of the PC board,
the wires in the holes will be free of
enamel. This will allow easy soldering of
the leads. Note the other wires can be
bent out of the way at the edge of the
core while you work on a wire. After the
first wire is nice shining copper, move on
to the next wire. After all four (4) wires
are completed, the next step is to tin the
wires. This is the process of coating the bare copper ends of the wires
with a thin layer of solder. This will help the soldering of the wires to
the PC board when the transformer is mounted to the board. I won’t
go into the soldering technique here, but all the transformer and
inductor leads will require tinning. Please ask for help when needed.

Once the leads of the transformer are tinned, they should be formed
for insertion into the PC board, see Figure 4 and Figure 7. Figure 7
is very important because it
shows just how the leads should
be arranged. Your transformer
must look just like the sketch on
Figure 7. It is necessary that the
colors match the figure so check
it now and before soldering the
leads in the PC board.
Correcting it later will be
difficult. One trick which helps
when mounting the toroid on the PC board is to trim the lengths of the
leads to slightly different lengths. This makes threading the leads into
the holes on the board easier by starting with the longer leads and
working to the shortest lead last. But do not trim them too short. Error
on the long side. The outer leads, one (1) and four (4), will require the
longer leads to reach through the board.
Before starting to insert try and
have the leads as close to the
pattern of the holes in the
board. The excess lead length
will be trimmed off after
soldering. After threading the
leads through the holes, pull the
leads snug so the core is on the
surface of the board but still
straight. After checking everything solder
the four (4) leads and trim the leads flush
with the bottom of the board. See Figures
5, 6 and 6B. Inspect your work and check
for solder bridges.

Now there is one important thing to do.
That is place a check mark or an X on T1
on Figure 9, the Expanded Board Layout.
Follow this procedure with all parts as
they are mounted. This is the record of
progress. You can also check the progress
in the write up if you want, Figure 9
should be the up to date record of the
parts mounted.
Congratulations. You have mounted T1
and completed the first step towards
completion of your PSWS. Take a break.

## T2 Winding and Installation
T2 is just more of the same. It is the same process as T1. The more is that T2 is the same eight (8) turns on the same toroid core, but it is
wound with a trifilar (three (3) wires twisted together instead of two
(2) wires). T2 and T3 have three (3) windings. One (1) green wire, one
(1)) red wire and one (TBD) wire. (Note the color has not been
determined at this time) Follow all the steps to wind the eight (8) turns
on T2 that you did to wind the eight (8) turns of T1. Go back to the T1
winding instructions and wind the core using the trifilar in place of the
bifilar wire. (Remember my dual use of the word wire.) Be sure to
distribute the turns on the core as with T1. Proceed as before trimming
the leads and removing the enamel. Allow a bit longer leads with this
transformer because there are now six (6) leads to thread into the
board. Once the enamel is removed tin all the leads.

Now here is where it gets more complicated. We now have six (6) leads
to get in the right place instead of just four (4) with T1.

It does mean that we need to sort out the three (3) windings. It is
important that the colors are correct. See Figure 8.
Once the leads are sorted out and trimmed for insertion on the board,
do one last check before soldering. Trim the leads, check for solder
bridges and T2 is done. Check off T2. Two down and one to go. Take a
break.

## T3 Winding and Installation
T3 is just like T2. More of the same. But, this time the more is less. T3 is
eight (8) turns just like T1 and T2 except the primary winding is only
four (4) turns. This is to undo the two (2) to one (1) ratio of
transformer T1. In this case, it is a one (1) to two (2) ratio. There are
some good reasons for doing this. One is it reduces the size or the four
(4) tuning inductors which you will be winding later. We could use a
second T1 transformer and then T2, and T3 would be the same. But we
were pushing the envelope to get as much on the board as possible. So
we put the one (1) to two (2) ratio between the primary winding and
the two (2) secondary’s of T3
The winding of T3 is started just like the previous two (2) transformers.
But, start by using the left over trifilar wire from winding T2 to gauge
how much of the trifilar strands was used in winding T2. Cut off the
extra wire but be sure to error on the long side. You may wish not to
do this step at all. I t o n l y s a v e s
h a v i n g t o w o r k w i t h t h e
e x c e s s l e n g t h o f t h e
t r i f i l a r w i r e . The only
reason it is suggested is that
you are going to wind four (4)
of the eight (8) turns and stop.
At this point, choose the red
wire and unwrap just this one
wire from the three (3) strands
of the free end of the trifilar
wire. Stop unwrapping when
you reach the core. You now
have a bifilar wire to complete
the eight (8) turns like the
previous transformers. Cut off
most of the unwound red wire.
Be sure to allow enough for
the lead.
Because of where the fourth
turn ends, the lead needs to be a b i t longer than normal. Now
you need to sort out the wires. The end that was unwrapped from
the trifilar is connected to pin two (2). The other end of that wire
connects to pin one (1). All the other wires connect as T2. Now you
know what you need to do to finish the last transformer.
Scrape off the enamel, tin the leads, sort them out like Figure 8, and
mount the toroid. Check your work and check off T3. Take a break. You
are through winding transformers. But not through winding toroids...

## Winding L5, L6 and L7
L5 to L7 are inductors that are used in filter functions. L5 is part of the
mixer IF (intermediate frequency) termination network. L6 and L7 are
part of a decoupling network on the DC power line.
These three (3) inductors are wound on the three (3) small toroids on
the capacitor parts sheet. Each winding is fifteen (15) turns of the
single strand #28 AWG red wire in the plastic parts bag. Cut three lengths of this wire eight (8) inches long. That is enough for the fifteen
turns. Thread the wire through the hole in the core and take the two
ends and pull them so the core is in the center of the wire. Take the
core in your left hand and holding it with the hole up and down.
Hold the top of the core and wire with your thumb and finger but the
bottom wire should be free. Now feed the long end of the red wire up
along the outer side of the core and pull it snug around the core and
on the right side of the top wire. This completes the first turn of the 15
turns.

Now smooth out the wire on the right (I’m right-handed) and thread it
down through the hole on the right side of the previous turn. Slowly
pull the wire through the hole in the core while watching the loop
getting smaller around the core. Manage how the loop is forming
around the core. It seems natural for the loop to want to tighten over
the previous turn. If necessary, push it to the right so this does not
happen. Once the wire is on the core be sure it has not overlaid the
previous turn. Be sure to check both top and bottom. Push the wire
turn close, but not tight, up against the previous turn if necessary. At
this point, you have two turns completed. By starting at the middle of
the wire, the amount of wire you need to control is half what it would
be winding from end to end. Continue this process until you are down
to about an inch of wire. At this point stop with this wire and continue
with the second half of the wire. Count the turns as you go. You should
have about two (2) inches of wire left when you get to fifteen (15)
turns. Count the turns and if it is correct, you have finished winding L5.
The best quality control is done while you are winding. With small
toroids, magnification is very useful. It makes counting turns much
easier. The winding should cover about two thirds (2/3 rds.) of the
toroid.
Now you can decide if you want to wind more toroids or prepare the
leads and mount L5. But the leads and mounting procedure is the
same as for the transformers, just fewer leads. With only fifteen (15)
turns, the turns need to be close but not tight against each other. You
need a small gap at the ends of the winding to fit the wires into the
holes in the board. You can push the turns around after finishing the
winding to some extent. But try to keep the turns tight against the
core. Be sure to leave enough wire at the ends of the winding for the
leads. Prepare the leads like the transformers and mount the inductors
in the same manner.
Continue until all three (3) of the inductors are mounted on the PC
board. Check off L5, L6 and L7 as they are mounted on the board.


