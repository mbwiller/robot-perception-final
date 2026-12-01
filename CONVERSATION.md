# CONVERSATION.md — alignment talk on the 25 questions, Mon 30 Nov 2026

Matt and JP talked through the 25 scoping questions for the final project ("Finding One Face in a Crowd", due Mon 7 Dec 2026, 5 pm) and recorded it in Granola. This file is the record of that talk:

1. Decisions at a glance
2. Record by question
3. Conflicts and open points
4. Transcript as recorded

The recording has a single speaker label, so who said what cannot be told apart, and the automatic transcript garbles some words. Where a decision is my reading of an unclear passage, it is marked "my reading". Sections 1 to 3 were written by Claude from the transcript; section 4 is the transcript, unedited.

## 1. Decisions at a glance

| # | Topic | Decision | Against the default |
| --- | --- | --- | --- |
| 1 | Search area | Queensboro Bridge south to the southern tip, about 1 km | Changed. Conflicts with remarks under 3 (open point A) |
| 2 | Crowd size | Video: 32 as the target, 40 ideal, fewer if rendering is too heavy. Statistics sizes not discussed, so 8, 16, 32, 64 | Changed, conditional (open point D) |
| 3 | Source of difficulty | The search itself: unexplored area, blocked views, remembering what has been seen. Not harsher conditions | Changed, partly open (open point C) |
| 4 | What the drone knows | (c) Starts with an empty map, no last-seen location, must detect people itself | Changed |
| 5 | Absent person, stopping | Absent in 1 trial of 5, declare at 99%, give up at 15 minutes | Default, with additions |
| 6 | How people behave | Everyone walks, no accessories, missing person behaves like the rest | Default |
| 7 | Hardware | DJI H20-class zoom camera, no thermal | Default |
| 8 | Operating rules | 20–40 m altitude, never within 30 m of a person | Default |
| 9 | Conditions | Midday and dusk yes; fog yes unless hard; wind yes if easy to integrate and show; no rain | Default, conditional |
| 10 | Trees | Block the view in the Python world too | Default |
| 11 | Flight model | (b) Full quadrotor dynamics, textbook §7.2, with a controller following the path | Changed |
| 12 | Altitude | Three levels | Default |
| 13 | Planning method | Information roadmap, grid as fallback | Default |
| 14 | How far ahead | Next look only; a two-look version as one comparison | Default |
| 15 | Looking while moving | Stop and hover to look | Default |
| 16 | Results to prove | Default set, with the emphasis on time to identify | Default, with emphasis |
| 17 | Dependency table | Heading, walking speed, head tilt | Default |
| 18 | Outside material | Welcome if very reputable, clearly cited and within the course's topics | Looser than default |
| 19 | Headline claim | "In stated conditions the drone finds the missing person by itself in X." Speed and novelty first, comparison second | Reframed |
| 20 | Run counts, agreement | No numbers chosen; Python and Unreal as close as time and compute allow | Open, defaults used as targets |
| 21 | Presentation | Not answered. Slides wait until there are outputs | Open |
| 22 | Video | 2–3 minutes, captions, split screen; must look very clean, like an operator's screen | Default, with emphasis |
| 23 | Reports | "One unified report", deferred | Open (open point B) |
| 24 | Who does what | Claude writes a shared tasks file split between Matt and JP | Decided |
| 25 | Cut order, sign-offs | All defaults agreed; campus photos on Tue 1 Dec | Default |

## 2. Record by question

### Read out at the start

- Grading: technical challenge, rigor, and effectiveness of the simulation and models, equally weighted. The graduate version also needs a mathematical analysis of why the models capture how measurements depend on robot state, environmental conditions and target characteristics.
- The face network identified all 16 MetaHumans in every condition tested (down to 6 pixels between the eyes, 60° off frontal), far better than the proposal's placeholder. The test was easy: people standing still, daylight, 20 m.
- Only 16 distinct faces exist. Trees block the view in Unreal but not in the Python world. This prompted a short exchange about what that means; it is settled under question 10.

### Decide these first

**1. Search area.** *Asked: the whole island (about 3 km) or the campus area (about 620 × 380 m)? Default: campus.*
- Decision: from the Queensboro Bridge south to the southern tip of the island (the Four Freedoms Park monument), about 1 km.
- Reason given: the south end can then be made more detailed, and the rest of the island "is just, like, there".
- Said: "From the bridge all the way south. So just, like, the south tip of the island. … I think that should be the search area."
- Note: the talk under question 3 describes searching the entire island from a launch point further north. See open point A.

**2. Crowd size.** *Asked: how many people in the video run, and which sizes in the statistics? Default: 16 in Unreal; 8, 16, 32, 64 in Python.*
- Decision: more than 16 in the video. 40 would be ideal, 32 is the working target ("even if we just doubled it to 32"), and drop back if it costs too much computation.
- People walk at random inside the search area: sidewalks, road crossings, the Cornell Tech campus, the riverside walks and the monument area.
- Sizes for the Python statistics were not discussed, so the default stands.
- Note: more than 16 people needs more than 16 faces. See open point D.

**3. Where the difficulty comes from.** *Asked: (a) geometry only, (b) stand-off rules and a weaker zoom, (c) harsher conditions, (d) lookalikes. Default: (b) and (c).*
- Decision (my reading): the difficulty is the search itself. The drone flies by itself over ground it has not seen, buildings and trees block its view, it keeps a record of what it has seen and whom it has ruled out, and it has to reach the missing person quickly.
- Harsher conditions are not needed as the source of difficulty: "I think we just control the environment … and we're just measuring speed, and we're just placing people in certain areas."
- Lookalikes were mentioned, but the sentence is unclear in the transcript and nothing was decided.
- Stand-off rules were not discussed here; question 8 accepts them.
- Launch point: a fixed staging place, described as the bridge where cars drive onto the island from Queens, where "some task force would be set up". It was noted as roughly the centre of the island, so the drone may go the wrong way first, clear that end, then turn back through areas it already scanned.
- A result they want: how fast the drone finds the person as a function of how far the person started from the drone.
- The search should be "deep learning based", and Bayesian networks may be used to keep track of what has been seen (the transcript says "beige numbers"; my reading). See open point C.
- The drone's kinematics may need to appear in the proofs.

**4. What the drone knows.** *Asked: (a) always knows where everyone is, (b) knows a position only while the wide camera sees the person, (c) must detect people first, with misses and false alarms. Default: (b), photo and map only.*
- Decision: (c). The drone has the reference photo and the map and nothing else. No last-seen location.
- Said: "this drone is starting with this empty map. It needs to find and search for people. And detect people and it doesn't just know where everyone is." Both agreed.

### Scenario details

**5. Absent person and stopping.** *Default: absent in 1 trial of 5; declare at 99%; give up at 15 minutes.*
- Decision: default. Fifteen minutes was confirmed as one battery.
- Added: the confidence behind a declaration may come from several passes over the island.
- Added: the drone should be fast in transit and slow down when looking at faces.

**6. How people behave.** *Default: everyone walks, no accessories, the missing person behaves like everyone else.*
- Decision: default. "They just need to randomly walk around within, like, the boundary that we set … in, like, a realistic way." Clothing, sitting and standing were called unnecessary complexity.

### Sensors and conditions

**7. Hardware to copy.** *Default: DJI H20-class zoom camera (20 MP, 120 mm); drone speed, zoom range and gimbal speed from that class; no thermal camera.*
- Decision: default. Thermal was discussed as something for night-time and then dropped: "don't really need a thermal camera."

**8. Operating rules.** *Default: 20–40 m altitude, never within 30 m of a person.*
- Decision: default.

**9. Conditions.** *Default: wind at calm, 5 and 10 m/s; fog at 10 km, 1 km and 300 m visibility; midday and dusk; no rain, no night.*
- Midday and dusk: yes ("definitely").
- Fog: yes, "but if it's hard to integrate, then, like, don't."
- Wind: yes, "if that's easy to integrate and visualize."
- Rain: no.
- Levels were not discussed, so the default levels stand.
- Note (my reading): this fits question 3. Conditions are things the experiments vary, as the handout requires; they are not the main source of difficulty.

**10. Trees.** *Default: they block the view in the Python world as well.*
- Decision: yes.

### Drone model and steering

**11. Flight model.** *Asked: (a) a point with a top speed and acceleration limit, pushed by wind, or (b) full quadrotor dynamics from textbook §7.2 with a controller following the path. Default: (a).*
- Decision: (b). "Let's go with b for question 11, final answer."

**12. Altitude.** *Default: three levels.*
- Decision: default.

**13. Planning method.** *Asked: cell decomposition, information roadmap or information potential. Default: the roadmap, with the grid as fallback.*
- Decision: default.
- The question "What is an information road map exactly?" was asked and the talk moved on without an answer. See open point H.

**14. How far ahead.** *Default: next look only; a two-look version as one comparison if time allows.*
- Decision: default. "I think we should have time."

**15. Looking while moving.** *Default: stop and hover to look; show the effect of drone speed on the measurement in a separate sensor test.*
- Decision: default. "I 100% agree with that."

### Math (the graduate requirement)

**16. Results to prove.** *Default: the region in front of a face where a look is worth taking and the information value of a look, both in full; the lower bound on time to identify as a stated result checked against simulation; the pixel budget as a short remark.*
- Decision: default, with "emphasis on the time to identify".

**17. Dependency table.** *Default: target characteristics are heading, walking speed and head tilt.*
- Decision: default. Head tilt "for sure"; speed because the drone stops to check a person.

**18. Material from outside the course.** *Default: only the time bound and the face network come from outside.*
- Decision: looser than the default. Outside material is welcome if it is very reputable, cited clearly, and in line with the topics of the course.

### Experiments and what counts as success

**19. Headline claim.** *Default baselines: fixed route, nearest person first, ours without motion prediction; report losses as they are.*
- Decision: the headline is that, in stated conditions, the drone finds the missing person by itself in a stated time. "We're focusing on speed and novelty here." A comparison ("Y% faster than a different method") is welcome but secondary.
- The default baselines were not disputed, and question 25 keeps the baseline comparison on the never-cut list.
- Reporting losses as they are was not discussed, so the default stands.

**20. Run counts and agreement.** *Default: 300 Python runs per condition; 10 Unreal runs plus the video run; Unreal times inside the middle 80% of the Python times; fitted score separation within 20% of measured.*
- No numbers were chosen. The principle stated: Python and Unreal should match each other as closely as time and compute allow, and the Python side should be fully integrated with the Unreal side.
- It depends on storage. Both computers will be used, with a shared Unreal project.
- Note (my reading): nobody objected to the default numbers, so they are the working targets.

### Video, slides, reports

**21. Presentation.** *Asked: were you selected to present on 7 Dec, and how long is the slot?*
- Not answered. Slides are deferred: "get everything working and get outputs that we could put in the slides."

**22. Video.** *Default: 2–3 minutes, captions, split screen of the map with probabilities and path, the wide camera, and the zoom camera with its score.*
- Decision: default. It must look "very clean" and read like the screen a real operator of this system would see.

**23. Reports.** *Asked: what is shared, what does each of you write alone, and which reports should Claude help with? No default.*
- Said: "we're basically gonna have the same same report … we're gonna work on, like, one unified report." Deferred: "don't worry about that for now."
- See open point B.

### Schedule

**24. Who does what.** *No default.*
- Decision: Claude turns this conversation into a shared tasks file with Matt's parts and JP's parts.
- Matt takes the harder implementation and the deeper reasoning, because his Claude subscription is the higher tier.
- JP takes the Unreal-heavy work, because his computer has the better GPU and he is already set up with Unreal.

**25. Cut order and sign-offs.**
- Cut order if behind: two-look planning, altitude levels, wide-camera detection, extra crowd sizes. Agreed.
- Never cut: the sensor fit on renders, the math section, the baseline comparison, the video. Agreed.
- Sign-offs: a written model spec with every number before any code, and the figure list before the report. Agreed.
- Island: frozen unless campus photos arrive by Wed 2 Dec. Agreed. Matt will take the photos on Tue 1 Dec in daylight.

## 3. Conflicts and open points

These are Claude's notes on the transcript, not things that were said.

**A. Search area against launch point.** Question 1 settles on the Queensboro Bridge to the south tip. The talk under question 3 describes the whole island, with the drone launched from the road bridge to Queens (the Roosevelt Island Bridge). That bridge is roughly 1 km north of the Queensboro Bridge, so it lies outside the area chosen in question 1. One of the two has to give.

**B. One report against the handout.** The handout says: "The final report, including results, is individual and should not be prepared in collaboration with the rest of your team", and allows "some overlap … primarily in terms of media, results, appendices, and references". A single unified report does not fit that wording. Either the instructor confirms a joint report is acceptable, or there are two reports that share figures, results, appendices and references and have separately written text.

**C. What "deep learning based" means.** Two readings: (i) deep networks are the sensors (a person detector on the wide camera, the face network on the zoom camera), the belief is Bayesian, and the route comes from the information roadmap of question 13; (ii) the flight policy itself is learned. Reading (i) is consistent with questions 13 and 16. Reading (ii) is not, and a learned policy cannot be analysed the way the graduate requirement asks.

**D. Faces beyond 16.** 32 people in Unreal needs either 16 more MetaHumans built, or some faces used twice. Repeating a stranger's face is harmless to the test, since only the missing person has to be unique.

**E. Sharing the project.** The final project folder is not a git repository. `sim/` is 7.6 GB, of which 6.7 GB is the Unreal side. A "shared Unreal project on both computers" needs a way to share code, data and MetaHuman assets, and JP's operating system, GPU and Unreal version need to be known.
*Update, 30 Nov, after the talk:* Matt created `https://github.com/mbwiller/robot-perception-final.git` with JP as a collaborator. It is not initialized yet. Still to settle: what stays out of it (the Unreal content, the textbook PDF, classmates' slides) and how the MetaHuman assets travel.

**F. Detection is both the centrepiece and third in the cut order.** Question 4 makes detecting people from an empty map the core of the project. Question 25 agrees a cut order in which wide-camera detection is the third thing dropped.

**G. South-end detail against a frozen island.** Question 1 wants the south end made more detailed. Question 25 freezes the island apart from the campus photos.

**H. Unanswered.**
- Question 21: whether the team was selected to present, and the slot length.
- "What is an information roadmap?" Short answer: scatter candidate drone positions at random, more densely where a look is expected to be informative; join nearby positions with straight segments that hit nothing, which gives a graph; then search that graph for the route that collects the most information for the flight time. It is the course's version of a probabilistic roadmap (Zhang, Ferrari and Qian, 2009; textbook §24.2). The model spec will state it exactly.

**I. Scope.** Against the defaults, the choices in questions 1, 2, 4 and 11 (larger area, more people, detection from an empty map, full quadrotor dynamics) add work. The agreed cut order is what keeps the plan inside the seven days.

## 4. Transcript as recorded

Granola, "Drone search project: 25-question specification review", 30 Nov. Unedited, including transcription errors and off-topic remarks.

> Okay. So it says here 25 questions numbered so you can refer them out loud. Each has my default and take default as a complete answer. I'll only have audio. So each one with a spoken decision that includes a number in We'll get screened at technical challenge, rigor, and effectiveness for simulation and models equally weighted The graduate version also requires a mathematical analysis of why the models capture, how measurements depend, on robot state, position, orientation, velocity, environmental conditions, target characteristics. Base network is far better than my proposal. Placeholder. On the 16 MediHumans, and named the right person 16 of 16 times, and every condition tested down to six pix between the eyes. And 60 degrees off frontal. At six, the probability of the does a little work. Test is easy. Though people sitting still daylight, 20 meters, nothing below six pistols beyond 60 degrees. Too small limits, only 16 distinct faces exist. The trees block the view in unreal. But not in the python world. Oh, what do we do about trees? The trees block away. The view It says the trees block the view in unreal. But not in the Python world. What does that mean? So we have trees on the island. In the Unreal Engine. If there's a person behind a tree, and you were to put a natural drone that we simulate in there, it's An unreal engine. An unreal engine, the tree is gonna block where the person is. You can't see behind the tree. But in the Python script that we're running, in this environment, the trees like, walking shit. You're not walking shit? No. So Asia. Well, I guess we'll we'll discuss it here. So decide these first. So here's the first four questions. Question number one, search areas. The whole island about three kilometers or the campus area the prototype uses? Default the campus area where the detail is. I think I think what we do is we have it be the entire island. Right? Or should we just do four L type? I think we need... Because, like, I I understand the entire island. Like, we can have people spread out across What about from... What about from the bridge? South? Like, all the way to the tip of like, where the Roosevelt Monument thing is. Which is from... Reach that way? From the bridge all the way south So just, like, the south tip of the island. Yeah. From the bridge that way. So I think that should be the search area. Because then we can make the south end of the island also more detailed. And have that be sort of personalization. Rest Island is just, like, there. Crowd size. How many people in the video run and which size the statistics? Default 16 in Unreal. One per phase, eight sixteen thirty two and sixty four in Python only runs. Which don't render flat. So how many people do you do you wanna have in the video Dude, I think if we could have, like, 40 people that'd be ideal. I don't know if that's too much to to render, though. But the way I was thinking about it is, like, if there's a... If these metahumans have a built in, like, random walk, area that we can define their boundaries, within our Roosevelt Island map that we're segmenting into this, like, south end section from the bridge down. Like, I would say that we should be able to to code them to, like, randomly walk around these bounds of, like, the sidewalks and, like, some, like, crossing the roads and stuff like that. Walking around campus at Cornell Tech. Is a big one. And walking on, like, the sidewalks that walk along New York as well as, like, the Rosewood Island Monument area. So I I think if we can get, like, even if we just doubled it to 32 people, like, I think that would be pretty cool. But if it's gonna require a lot of computational complexity, I think we should should pivot from that. Would you agree? I'm sorry. Can you close your computer? I wasn't even looking at it, bro. Alright. Next question. Where the difficulty comes from, given the face test results. Accept an easy sensor and make it a geometry problem Reach the front of each face with a clear view fast. B, add standoff rules in a weaker Zoom, Say look is informative, but not decisive. See harsher conditions, fog, dusk, wind. D, look alikes. Default b and c, it's what's saying. Add standoff rules, any weaker Zoom, so look is informative but not decisive. And harsher conditions like fog dust when You know, it's a good question. I think I think in the the whole point of us finding people is identities so we can do identical people. Or just pick an environment Yeah. Maybe Yeah. Maybe maybe the way we pivot is we take advantage of the fact that Unreal Engine you know, has these blockers. And the way I was thinking about it is kind of, like, one of the examples that she had in the beginning of this semester. Where know, you have some robot in an environment like it sees certain things in its environment. And tracks records and it's seen them, But I was thinking we were also gonna have this drone fly around, like, autonomously. Mhmm. To which that's why I was thinking originally, like, we do the whole entire island. Because then, you know, we could measure, like, the the speed at which the drone like, finds the person like, relative to the distance, like, how far away the person is from the drone to start with. And we could also look into like, just how how the drone is is determining its path and, like, using deep learning and and potentially even beige numbers to then like, traverse the map and know what it's already seen or detected. And try to find the person's quickly and optimally as possible. I think that would be a cool project. So I guess So we measured the distance between us and the person first or the drone and the person first, and then us first, Will we place the drone in some controlled starting place? Which could just be, like, you know, you know the one the one bridge where people are able to drive onto the island coming from a Queens. Yeah. Or Long Island City Or wherever. That sort of area could be assumed to be, like, where some task force would be, like, set up, deploying, strong. And so that could be our origin. And then the drums fly over the water and then come over here. Yeah. But that's also conveniently sort of, the center of Roosevelt Island, the center of the map. And so there's going going to naturally be the cases where there's someone on the north end of the island and the drone first decides to go south. Mhmm. And it searches through all of the south part of the island Like, identifies certain people as not being the target And then has to to basically pop a U-turn And search through the entire rest of the islands while going through some areas that maybe it's already scanned. And so then I think we don't really need to have condition c for question three, which is, like, harsher conditions, fog, dust, wind. I think we just control the environment Yeah. And we're just measuring speed, and we're we're just placing people in certain certain areas. And and a key component of this project is certainly like, you need the door. Oh, wait. Never mind. I'll Like, certainly, this drone search being deep learning based I also think that, like, we might want a little bit of, like, how we're designing the kinematics of this drone maybe if necessary. In our proof that we have to ray. Mhmm. Okay. Question four. What the drone knows. At takeoff, it has reference photo and the map. Does it also get a last seen location in flight? So a it always knows where everyone is. B, it knows a person's position only. While the wide camera sees them and predicts from the walking model otherwise, c, it must first detect people with misses and false alarms using the midterms detection model. Default photo photo map only and b Option c matches the proposal's wording but costs about a day. I think we definitely see We want this to be such that this drone is going through the island and all of it begins as unexplored territory, And the thing is, like, we're able to commit a lot of time and effort into doing this. And we want that to be the component where it's like the drone is starting with this empty map. It needs to find and search for people. And detect people and it doesn't just know where everyone is. Do have anything to add? Do you have anything to add? No. I completely agree. I also think, like, the drone be able to, like, shouldn't know where people were or anything. I I should just come in fresh and be able to you know, detect shit and then see that that's not the person who's looking for it and go over and detect Yeah. Yeah. Scenario details. Question five, absent person is stopping. Do some trials have the missing person absent? And can the drone declare not here? At what probability does it declare, and when does it give up default? Absent in one trial of five, Declare at 99%. Give up at fifteen minutes. One battery. I agree. I agree. I agree. Yeah. But Yeah. Is fifteen minutes too long? Or No. No. No. That's one battery this drone has. Okay. Yeah. I think that's perfectly accurate. So... Yeah. And and I think the accuracy that it declares do you think it should come from, like, multiple passes of the island? Yep. Also, I think this drone should be relatively fast. Like, it should be a pretty quick drone. Yeah. But it also needs to, like, slow down when detecting people's faces. So that's Safi. We gotta put that in. Question six. How people behave. All walking the paths at 1.1 to 1.6 meters per second. As now or also standing, sitting in groups heads down at phones, hats or hoods, Does the missing person behave differently? Default, everyone walks. No accessories. The missing person behaves like everyone else. Mhmm. I Lean... I'm leaning on the default. Yeah. Just just keep keep that simple. They just need to randomly walk around within, like, the boundary that we set. So, like, they need to walk around in, like, a realistic way, but we don't need to spend too much time on, like, how they're dressed or if they're sitting or standing. That's unnecessary complexity. Alright. Question seven, hardware to copy. Default. The prototype's zoom numbers match the DJI h 20 class camera. 20 megapixels, a 120 millimeters, So the drone speed, zoom range, and gimbal speed from that class. No thermal camera. Although the proposal mentioned one. The proposal is probably mentioning it for nighttime. Mhmm. We wanna have, like, a nighttime? In which case, we could use thermal. Yeah. Or no? Like, what does the proposal say about, like, does it say about two different sensing methods? And that's why we're trying to use thermal cameras. Or is it just saying thermal and regular cameras need to be used? So our proposal is saying, like, finding one face in a crowd. So we have a drone tracking and pedestrians on the Cornell Tech campus. It must decide which of them, if any, is a missing person. In the least time. With a bounded false identification rate. So it's a quad quadrotor with a zoom camera. Pedestrians follow Markov motion model. Face recognition convolutional neural network is a sensor. It's match for z for pedestrian j, separates the missing person from a stranger. Through this dysfunction. Base... Yeah. So... And then I mean, this is... So z is conditionally z given x is approximately normal. With d prime j, which is last year's... I wrote G is not clearly defined here. But, basically, We're saying we're creating a model of the island with a synthetic crowd a pretrained face CNN, So back to question seven. Know, I think don't really need a thermal camera. Yeah. Alright. Question eight. Operating rules, lowest altitude, highest altitude, closest approach to a person. The prototype flies at 10 meters. And stays 12 meters away, which is closer than unexpected real operator fly default. 20 to 40 meters altitude never within 30 meters of a person. I agree. I I can't range those distances. But, like, you're Yo. It's saying the prototype flies at 10 meters away. You know, you can't visualize 10 meters? It's like it's like what the other wall would be from here. Like, outside. That'll be far. Well, it's a it's a drone. Like, it's a drone flying near you at 10 meters. This is saying 20 to 40. I agree with 20 to 40. Yeah. I agree. Conditions, they handle one's conditions that affect both the robot and the measurement, which ones at the levels default wind at calm five and ten meters per second, which pushes the drone and shakes the camera. Fog at 10 kilometers. One kilometer and 300 meters visibility. Midday and dusk, no rain, no night, Definitely no rain. I think wind is good if that's easy to integrate and visualize. I think fog is definitely good. Because it's also easy to visualize. But if it's hard to integrate, then, like, don't. And then dusk, I think, would be good. Midday and dusk, definitely. Midday is, like, the default. Dusk as well. Trees, should they block the view in the Python world as well? Ethel, yes. This is question 10. About trees. Trees, did you block the view? I'd say yes. Yeah. We'll go with yes. Drone model and steering, flight model, which is professor Ferrari expect. This question 11. From what she stressed in lecture a. A point with a top speed and acceleration limit pushed by wind. B, full quadcopter dynamics from textbook 7.3 with the controller following the path. Flight model. Slack model for the drones? Yeah. The options are a point with a top speed and acceleration limit pushed by wind. Or b, full quad copier dynamics from textbook 7.2 with a controller following the path. I think the Well, its default is a. Floated by wind. The Yeah. We should have the full quadcopter dynamics. I think. No. We should. Yeah. We should. Let's go with b for question 11, final answer. Alright. Question 12, altitude. Fixed a few levels or free in three d. Default three levels. Sure. Yeah. Three levels. Good. I agree. Go with the default. Question 13, planning method. The prototype uses a grid of three cells with shortest pass. Depicts... And picks the look that gains the most information per second of flying. The proposal promise and information road map which course method, can you both explain at a whiteboard? Cell decomposition, information road map, or information potential? Default the road map as promised. With the greatest fallback. What is an information road map exactly? This context? I think I think we should go with an information road map. Here. And we can have the... Yeah. That's the default that clause suggests. Because information road map is what we were talking about. Before. Question 14. How far ahead? Next, look only for a sequence of two or three. Default next look only, a two look version as a one comparison of time of allows. Next look only for people. Recognition. Yeah. Yeah. I think next week only. And then two look version as one comparison if time allows. I think that's that's fair. However, I think we should have time. Question 15. Looking while moving. Stop and hover for each look. Two seconds now. Or look in flight and accept blur. Default. Stop and look. And show the effective drone speed on the measurement and accept sensor test. I completely agree. I 100% agree with that. Yeah. Question 16, results approved. Yeah. Give me another. Mebo? Give me another. 100%. Alright. Wait. We... Dude, we have 10 more questions. Let's finish that, and then we'll pull forward. Fuck. Just order it now. Alright. I'm just gonna read it out, but you can you can do that. Question 16, results approved. The proposal listed for all four or fewer done thoroughly. The pixel budget, Search and identification can't share a frame. Two, the shape and reach of the region in front of a face where a look is worth taking. Three, the information value of a look Four, a lower bound on time to identify. Default the middle to the bound as a stated result checked against simulation. The pixel budget as a short remark. Yeah. I think we definitely want a time to identify which we talked about in previous questions. And I do I do agree that the middle two which is I guess, yeah. I think yeah. I think the pit... Pixel budget as a short mark is good. So I I agree with you, but, like, emphasis on the time to identify. They give you cash. We need cash. Do this. Let's do this first. Question 17, dependency table. One equation, one experiment, and one figure. For each item, the handout names, which target characteristics count, heading, walking speed, head tilt, height, default heading speed, and a head tilt. Head tilt for sure, speed, because that's when it's stopping to detect a person. Yeah. Agree with the default. Question 18, material from outside the course. How much is welcome? Do you follow every model sites its lecture or textbook section? Only the time bound in the face network. Come from outside, and both are introduced from scratch. You know, I think for this one, like, you can be a little bit looser with what comes from outside the class. As long as it's, like, very, very reputable. And sorted very sourced and cited very clearly. And, like, in line with just, like, the overall premise of this course, meaning, like, the topics covered in this course. But we can go beyond, especially for the sake of this this project. Question 19. Headline claims. The one sentence you want to say on December 7 with numbers in it, For example, finds a person in the medium of x seconds y percent faster than checking the nearest person first. With under 1% wrong identifications. Which baselines? What do you do we do if ours doesn't win in some condition? Default, fixed route, nearest person first, and ours without motion prediction. Report losses as they are. This is kind of an ambiguous question. But this is the headline claim. Like, what is the headline claim for this? I think the headline claim is that in certain conditions, like, the drone can autonomously find the missing person in this amount of time And this is really impressive. And if we have comparison of, oh, it's y percent faster, than a different method, sure. But I think we're focusing on speed and novelty here. Of us finding the person. Through the drone. Yeah. Question 20, run counts and agreement How many Python runs per condition? How many full unreal runs with the real network in the loop, and how close must the two be? How well must the fitted sensor model match? The measured scores? Default, 300 Python runs per condition. 10 unreal runs, plus the video run, unreal, times inside the middle 80% of the Python times. Fitted separation within 20% of measured Yeah. I think the two of them well, yeah, it's all dependent on storage, and we're we're doing this on both of our computers. Gonna have a shared unreal project. But the real question is, like, you know, we want the Python that's running in the background to be as like, realistically and fully integrated with the unreal engine system as possible. So I think within, like, the time constraint and the the compute constraint, we wanna have them as close. As possible. With each other. Would you agree? Yeah. Question 21, presentation. Were you selected to present on December 7, and how long is the slot Default, I build the slides the plain academic style either way. It says the handout accepts a deck. As media. Yeah. So don't worry about the slides now. We should just get everything working and get outputs that we could put in the slides, but don't worry about the slides for now. Video length, voice recaptions, must have shots default. Two to three minutes. Captions, split screen of the map with probabilities and path, the wide camera, and the zoom camera with its score. Yeah. That that sounds nice. 100%. But, like, that shit gotta look good. Yeah. It should look it should look it should look very clean. Yeah. The video should look very clean and and almost, like, realistically presented. As what an actual output screen that someone like operating this in this setting would see. Question 23 reports their individual, and the handout allows overlap in media results. Appendices, references. What is shared? What does each of you write alone? And which report or reports do you want my help on? No default. This one is yours. So I think for this, like, we're basically gonna have the same same report. This is more of a like, like, group project than the midterm project was. And we're much more capable of of working on this together. So don't worry about that for now. And we're gonna work on like, one unified report Question 24, who does what over the seven days, including what? Runs on JP's laptop? No default. So after you're gonna take this conversation, not MD file, that I'm about to give you, which is the entire conversation of us chatting about these 25 questions. And gonna basically create a a shared tasks file and then, like, within that tasks file, you break out JP's components and my components. And please recognize that I'm using a higher paid cloud subscription than JP so I can do like, more of the harder implementation than JP from an agentic perspective. And more deeper thinking. But for Unreal Engine JP's computer itself, has better GPU, and he's also integrated with Unreal Engine. So if we can really, really optimally split up the tasks that would be incredibly perfect. For question 25, cut order and sign ups, if we fall behind, what goes first? Where do you want to approve before I continue? Is the island frozen? Default. Cut. Order to look planning altitude levels, wide camera detection, extra crowd sizes. I agree. Never cut. The sensor fit on renders the mass section. The baseline comparison of video. I agree. Sign offs, a written model spec with every number before I code. And the figure list before the report. I agree. Island, frozen the left campus photos arrive by Wednesday, December 2. I agree. And regarding the photos, I'm going to get them tomorrow during the daytime.
