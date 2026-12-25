## v0.49.1 (2026-12-25)

### Fix

- **electrical**: keep junction boxes off bundle lanes as drawn with pad stacks

## v0.49.0 (2026-12-25)

### Feat

- **drawing**: number cable passes P1, P2… on the wiring sheet and in their cards

## v0.48.0 (2026-12-24)

### Feat

- **epd**: draw the sleeves of a cable pass in its pinned hint

## v0.47.0 (2026-12-24)

### Feat

- **epd**: show cable passes as own objects with a card
- **drawing**: mark junction boxes JB and bundles B in Latin
- **electrical**: route cables through a wall only straight across
- **electrical**: split light between switches without controls
- **viewer**: wait for the background build
- **service**: background build queue for viewer edits
- **pipeline**: delivery files on demand

## v0.46.0 (2026-12-24)

### Feat

- **admin**: chat section per project with the full talk
- **viewer**: forward card and assistant talk hidden from studio feed
- **service**: assistant talks freely, studio sees only forwarded talk

### Perf

- **drawing**: vectorize room label spot search with shapely
- **electrical**: build memo for whole wiring results

## v0.45.0 (2026-12-24)

### Feat

- **admin**: feedback list and client page follow-up
- **viewer**: sheet, price and setup chat follow-up in the web app
- **service**: viewer threads, access and project store follow-up
- **electrical**: wiring routes, boxes and mounting follow-up
- **drawing**: ceiling, elevation and sheet follow-up for the wiring
- **viewer**: work board replaces the work list in the viewer
- **service**: work feed and variant comparison in the viewer API
- **viewer**: ask the assistant about a plan point or drawing object
- **service**: answer drawing and mounting questions in the chat assistant
- **plumbing**: switch plumbing off for new projects
- **drawing**: wall elevations and split ceilings as working drawings

### Fix

- **plumbing**: put the plumbing.yaml heading above its rules in the prompt

## v0.44.0 (2026-12-23)

### Feat

- **drawing**: ceiling cable view as a working drawing

### Fix

- **electrical**: fixing step is a maximum of 500 mm

## v0.43.0 (2026-12-22)

### Feat

- **viewer**: download DXF per room (ZIP) from the drawing menu
- **drawing,service**: DXF per room for the installer in rooms.zip

## v0.42.0 (2026-12-22)

### Feat

- **viewer**: show the setup chat as feed start, captions say Assistant
- **service**: assistant on by default and keep the setup chat

## v0.41.2 (2026-12-22)

## v0.41.1 (2026-12-22)

### Fix

- **drawing**: keep ceiling view labels clear of each other

## v0.41.0 (2026-12-22)

### Feat

- **viewer**: device face and box placement in the wall and ceiling views
- **drawing**: show fixing rows on ceiling views, drop rough-in sheet

## v0.40.0 (2026-12-22)

### Feat

- **electrical**: route wiring round other lights and space boxes apart

## v0.39.0 (2026-12-21)

### Feat

- **viewer**: one interface for all roles, pick list and box schemes
- **electrical**: check ceiling lines running over other lights
- **electrical**: put junction boxes of a room in a row

## v0.38.0 (2026-12-21)

### Feat

- **viewer**: outdated work marker and sheet legend, palette updates
- **service**: work plan digest with migration 0034
- **drawing**: update layers, lighting and sheet highlights
- **electrical**: add junction boxes and stage order after plaster
- **electrical**: ask which key turns on each switch in code
- **viewer**: purchase view in the tasks tab and studio product catalog
- **purchase**: studio product catalog and project purchase API
- **purchase**: reserve and whole packs for material purchase
- **viewer**: name the LED feeds layer and show it with points
- **lighting**: mark LED feed points, strip class and supplies at the strip
- **estimate**: list LED strips by class with profile, supplies and low-voltage cable
- **electrical**: compute LED strips, supplies and low-voltage lines by class

## v0.37.1 (2026-12-21)

### Fix

- **viewer**: take a typed ceiling height as the answer in setup chat

## v0.37.0 (2026-12-20)

### Feat

- **viewer**: show note threads as a chat with the note accept button
- **core**: reset setup also drops the panel backup from the model

## v0.36.0 (2026-12-20)

### Feat

- **viewer**: add a coordinates layer group to the rough-in layers
- **drawing,docs**: add coordinate layer and rulers to the rough-in sheet

## v0.35.0 (2026-12-20)

### Feat

- **viewer**: choose a line where several lie under the cursor
- **sheets**: split a room too large for 1:10 into rough-in fragments
- **sheets**: one rough-in sheet per room with every row bound
- **viewer**: show where to shoot a fixing in the pinned hint
- **viewer**: add the rough-in sheet to the electrical menu
- **electrical**: add the rough-in sheet with boxes and fixings
- **viewer**: pick a cable from a stack and ask about the selected object
- **viewer**: light the whole way up to the panel on click
- **service**: answer checks, quick replies and LLM analysis cache
- **deploy**: add flow risks check since the last tag
- **electrical**: route cables round short ledges inside one room
- **viewer**: add sketch first visit, setup chat and reset in the viewer
- **service**: add setup reset and close work tasks without prices
- **electrical,epd**: estimates show quantities while prices are off

### Refactor

- **api**: move the thread view out of viewer_threads.py
- **sheets**: split stages.py into stage panels and elevation sheets
- **drawing**: split labels and tables out of the wiring sheet
- **electrical**: split point power and ratings out of loads
- **electrical**: split core colours and box result types out of box_joints
- **electrical**: split wiring_routes and wiring_links

## v0.34.0 (2026-12-18)

### Feat

- **electrical,viewer**: add cross switch, 2-3 core cables, fewer boxes

## v0.33.1 (2026-12-18)

### Fix

- **deploy**: add libgl1 and libxcb1 so either OpenCV build starts

## v0.33.0 (2026-12-18)

### Feat

- **electrical,viewer**: add wiring path "axes" and make it default
- **viewer**: add the sketch layers of the electrical sheet
- **viewer**: split the login screen into two tabs and remember the last one
- **epd,viewer**: draw real sockets, switches and own boxes in 3D
- **service,viewer**: open the chat to owners of personal projects
- **service,viewer**: upload a project without an account and get an access code
- **admin**: add the intake queue, studio plan and source deletion
- **viewer**: add upload, waiting and legal pages with account deletion
- **service,db**: accept design uploads into the operator queue
- **drawing**: keep point labels off cable lines
- **viewer,service**: add a chat button for the client
- **service,viewer**: keep chat assistant off until admin enables it
- **viewer**: show the studio the assistant's monthly spend
- **admin**: switch the chat assistant and set its monthly limit
- **service**: limit the chat assistant's spend per person, project and server
- **viewer**: show assistant replies with confirm buttons and request card
- **service**: add client chat assistant with request queue

### Fix

- **service**: pass every confirmed chat request to the AI edit

### Refactor

- **viewer,service,admin**: say «аккаунт» instead of «учётка» in the interface

## v0.32.0 (2026-12-16)

### Feat

- **storage**: keep project files in a Cloudflare R2 bucket

### Fix

- **viewer**: use default button size for the revision menu

## v0.31.0 (2026-12-15)

### Feat

- **viewer**: draw cables of one conduit as one line in the viewer
- **viewer**: client assistant chat and general threads in the studio
- **service,db**: link a question to a point or wall and add general threads
- **electrical,drawing**: draw a shared conduit as one line
- **electrical,drawing**: stack up to three flat cables on one pad

### Fix

- **electrical**: take a short stretch beside power instead of a detour
- **db**: run migration 0017 with the current ORM

## v0.30.0 (2026-12-14)

### Feat

- **viewer**: draw the 45° sconce entry on the elevation canvas
- **electrical,drawing,viewer**: bend sconce drops at 45° and feed sconces from their switch
- **electrical**: warn about one frame written with two offsets
- **viewer**: paint cables, boxes and point symbols in the theme ink
- **drawing**: draw cable lines in one graphite ink, told by weight
- **electrical**: put wet-room boxes on the dry room ceiling by the door
- **electrical**: run cables of a ceiling box to one wall as one line
- **electrical**: put wet-room boxes outside by the door, add wet check
- **viewer**: open any place of several symbols on hover
- **electrical**: lay parallel cables of one circuit side by side
- **viewer**: declutter the viewer screens
- **viewer**: add the Storybook showcase and landing screenshots
- **viewer**: show the core studio price as the base in the price list
- **deploy**: studio-prices also pulls the core studio's price list
- **service**: core studio price list is the base of every studio
- **drawing**: keep point labels off cable lines

### Fix

- **electrical**: do not guess lights named in a plain switch's controls
- **electrical**: split junction boxes by room zones
- **drawing**: thicker wall hatch lines at a sparser step

## v0.29.3 (2026-12-05)

### Feat

- **viewer**: offer the blueprint theme to the platform owner

### Fix

- **viewer**: keep point labels off their sockets on screen

## v0.29.2 (2026-12-05)

### Feat

- **viewer**: draw wall hatch in grey-white on the dark theme

## v0.29.1 (2026-12-04)

### Fix

- **viewer**: do not grow wall pieces as cards

## v0.29.0 (2026-12-03)

### Feat

- **drawing**: draw wall hatch in orange as in the reference sets
- **electrical**: check mounting rules on the finished wiring
- **viewer**: note composer as a side panel with a pinned anchor

### Fix

- **electrical**: give a lone group under a shared RCD its own RCBO

## v0.28.0 (2026-11-29)

### Feat

- **service,viewer,db**: add question threads, notes mode and revisions
- **electrical**: count fan and hood outputs, tie switches to controls

### Fix

- **service**: say that a revoked access code was revoked

### Refactor

- **service**: split db models, access, admin, auth, llm analyzer and viewer_db
- **epd,drawing,model**: split large modules
- **viewer**: split Viewer page, types and painters
- **electrical**: split routing, panel, elevations, mounting and floor heating into modules

## v0.27.0 (2026-11-28)

### Feat

- **admin**: refine events, projects and users pages
- **viewer**: studio access screens, box wires and cable route
- **service**: studio access API and database for project sharing
- **electrical,drawing**: general notes, wiring marks, osifont lettering

## v0.26.0 (2026-11-28)

### Feat

- **viewer**: show money with two decimals
- **estimate**: count money to the cent (migration 0023)
- **electrical**: cable passes with PVC sleeves and firestop foam
- **projects**: add a cooktop line to some project and confirm its panel groups

### Fix

- **prices,service**: plumbing prices on the price page, reject non-finite money
- **electrical**: size sleeves by cable section, share low-voltage sleeves, B1 foam
- **viewer**: round money half up like the backend above 1000
- **projects**: keep the server's answer log entries in some project

## v0.25.0 (2026-11-28)

### Feat

- **viewer**: show questions as threads in the database viewer
- **api**: add question thread endpoints and installer rights
- **service**: check accepted thread answers with the AI
- **db**: add question threads and access term columns
- **admin,service**: add clients section and studio price and profile to admin
- **service,viewer**: open the studio price list to owner and designer only

## v0.24.0 (2026-11-27)

### Feat

- **viewer**: show finish materials as a bill of quantities without prices
- **electrical,plumbing,epd**: take estimate prices only from the studio list
- **viewer**: download the estimate sections as an Excel file

### Fix

- **electrical**: break the price_list import cycle in estimate

### Refactor

- **viewer**: describe the studio price list without a file name
- **service,projects**: keep studio prices and profile only in the database
- **electrical,pipeline**: name the studio price list in estimate texts
- **electrical**: split estimate into the estimate package
- **electrical**: split estimate.py into items, quantities, price list, texts and files

### Perf

- **sheets**: remember router searches for the whole document build

## v0.23.0 (2026-11-26)

### Feat

- **viewer**: choose Wago or crimp on the studio price page
- **service**: read and save the splice method on the studio price page API
- **deploy**: send and pull the studio price list with server.py studio-prices

## v0.22.2 (2026-11-25)

### Fix

- **electrical**: name switch flush-box joints, drop clamp lines from the estimate

## v0.22.1 (2026-11-25)

### Fix

- **electrical**: no joints for looped sockets, only in switch flush boxes

## v0.22.0 (2026-11-25)

### Feat

- **viewer**: show back-box splices on the wiring sheet and point cards
- **electrical**: joint back-box splices with Wago clamps or crimps
- **service**: build work plan draft only from enabled services

## v0.21.0 (2026-11-25)

### Feat

- **deploy**: let server send remove a project price list
- **viewer**: show materials on the studio price page
- **core**: layer project price list over studio prices

## v0.20.1 (2026-11-25)

### Fix

- **electrical**: drop master switch point when master is answered no

## v0.20.0 (2026-11-24)

### Feat

- **viewer**: work board with tabs, cards and stage widgets
- **service**: shrink photos before storage
- **electrical**: drill partitions inside one room for cables

## v0.19.1 (2026-11-24)

### Fix

- **viewer**: keep back button on first step and put PDF button above

## v0.19.0 (2026-11-24)

### Feat

- **viewer**: print the estimate report as A4 HTML and PDF
- **viewer**: mark provisional values with a warning triangle
- **viewer**: add single-line panel diagram data to the .epd
- **electrical**: price floor heating controller and UTP cable

### Fix

- **electrical**: check breaker against assumed cable and set demand factor

## v0.18.0 (2026-11-23)

### Feat

- **admin**: icon actions and stable tables in the admin

## v0.17.0 (2026-11-23)

### Feat

- **admin**: copy issued access codes in the admin; drop env codes
- **electrical**: mark mock material totals as provisional
- **deploy**: ship backs up, rebuilds and updates the local copy

## v0.16.0 (2026-11-23)

### Feat

- **electrical**: weigh 12 V LED lines in routing and warn on long strips
- **viewer**: hide sections of services switched off for the project
- **admin**: add service checkboxes to the project card
- **service**: add per-project services switched in the admin
- **electrical**: cost ceiling passes and reuse routed holes

### Refactor

- **electrical**: split wiring and break up long elevation functions

## v0.15.1 (2026-11-22)

### Refactor

- **viewer**: drop the work-outside-estimate list from the estimate tab
- **electrical**: drop the "work outside the estimate" section

## v0.15.0 (2026-11-22)

### Feat

- **deploy**: send every model file to the server except wiring.yaml

### Fix

- **core**: skip a removed panel group in answers instead of failing the build

## v0.14.0 (2026-11-22)

### Feat

- **viewer**: grey out the floor heating sheet until its release
- **electrical**: hold floor heating back until the next release

### Fix

- **admin**: keep action buttons in one line inside table rows

## v0.13.0 (2026-11-22)

### Feat

- **viewer**: add a client tour of the project view
- **electrical**: list work outside the estimate once per table
- **viewer**: show cable length labels only for a selected line
- **electrical**: add a free site survey stage to the work plan

### Fix

- **viewer**: recalculate wiring changes with open panel questions
- **viewer**: keep a pinned hint when the sheet loses focus

## v0.12.0 (2026-11-18)

### Feat

- **viewer**: show heating, box scheme and trace in the viewer
- **pipeline**: add wiring trace and rebuild out/ for 3 projects
- **drawing**: draw heating scene and box cards in sheets
- **electrical**: add route frames, bundles and low-voltage panel zone

## v0.11.0 (2026-11-17)

### Feat

- **electrical**: route low-current cables from their source point
- **db**: keep questions and answers as revisions in tables
- **drawing**: tint the heated area warm with a red frame
- **drawing**: draw the heated area as a tint and label each zone on its sheet
- **viewer**: show work and materials apart in the tasks tab
- **viewer**: split the plumbing total into work and materials
- **viewer**: ceiling lines and floor heating table in the side panel
- **electrical,drawing**: lines on ceiling views and fixing steps 500 mm
- **drawing**: wall fill, window sills and a plan legend
- **drawing,electrical**: floor heating legend and cut-outs on the floor
- **viewer**: drop manual route editing, the build computes routes
- **drawing**: frame bundle length labels over the cables
- **electrical**: share RCDs by zone in the standard panel scheme

### Fix

- **deploy**: replace a real access code with a placeholder in .env.example
- **electrical**: wrap long floor heating misfit message
- **deploy**: send intake.yaml to the server with the model files
- **core**: keep each outer face at a collinear joint
- **drawing**: smaller sheet text sizes and anchor-touch leader rule

## v0.10.0 (2026-11-15)

### Feat

- **viewer**: hard shadows with square corners, no stepped shadow
- **drawing**: all sheets drawn at 1:25, larger scale only if plan does not fit
- **viewer**: estimate sections separated by lines
- **viewer**: project card plan draws windows as glass in the gap
- **viewer**: plan labels larger on screen, outlined, facing walls together
- **drawing**: plan labels and dimensions placed without overlaps
- **electrical**: RCD scheme, phases and floor heating protection
- **viewer**: floor heating tab and furniture layer cards
- **service**: analyze --stages for furniture and floor heating
- **electrical,model**: floor heating zones and furniture.yaml

### Fix

- **electrical**: jumper inside one wall frame runs straight along the wall
- **electrical**: standard panel puts every power group on its own RCBO

## v0.9.0 (2026-11-14)

### Feat

- **viewer**: thermostat sign, new theme and stable scrollbar gutter
- **electrical**: add thermostat point type for floor heating

### Fix

- **service**: restore lost source files on push and project import

## v0.8.0 (2026-11-13)

### Feat

- **viewer,deploy,docs**: add a What's new window from CHANGELOG.md

### Fix

- **electrical,drawing,viewer**: name section totals plainly

## v0.7.0 (2026-11-13)

### Feat

- **viewer**: draw the whole frame of points in the pinned hint
- **viewer**: draw an engineering grid under the sheets
- **viewer**: group the layers panel into sections with their own eye
- **epd**: show the whole frame of points in the pinned hint
- **electrical,drawing**: share conduits, route LED lines and one feed per group
- **model,drawing**: name walls with Latin letters in wall codes
- **viewer**: strike through declined steps in the overview list
- **viewer**: rework wizard footer, required steps and backup later
- **electrical,drawing,viewer**: draw cable turns as bend-radius arcs
- **electrical**: add comb busbars and split materials by stage
- **viewer**: add a two-level header menu by domains
- **electrical,viewer**: add LED supply box and extra work options
- **service,deploy,admin,docs**: run locally as on the server
- **viewer,agents**: add ui atoms, type scale and debug block names

### Fix

- **viewer**: keep wall pager rows square and capitalise wall names
- **viewer**: centre the zoom rail buttons again
- **viewer**: keep the accent fill on a pressed bare button
- **electrical**: use 4x1.5 between pass switches without a box

## v0.6.0 (2026-11-12)

### Feat

- **electrical,drawing,viewer**: route drops beside openings, drop conduit entries
- **service,db,viewer,admin**: add product feedback from the viewer

## v0.5.1 (2026-11-12)

### Feat

- **electrical,drawing,viewer**: mark material prices as a placeholder

### Fix

- **drawing**: draw panel sheet rails as in the chosen enclosure

## v0.5.0 (2026-11-12)

### Feat

- **service,db,viewer**: add the Tasks tab, acceptance ticks and acting for the client
- **electrical,drawing,viewer**: show room ceilings on elevations, drop mounting sheet
- **electrical,viewer**: assume group cables on the panel, stack switches
- **service,db**: add installation by tasks with plans, photos and payments
- **electrical,plumbing**: draft installation tasks from the estimates
- **viewer**: layer electrical views by system, light links in 3D, socket stacks
- **electrical,drawing**: add mounting sheet, light chains, LED supply and wall names
- **service**: ask for a PDF instead of reading DWG and DXF sources
- **viewer**: overview progress, zone floors, backup peak, splash and wall grid
- **core,service,db**: client questions with studio review, client access code
- **core**: room zones as plan floors, low-voltage cabinet, wiring neighbours
- **electrical**: size the backup bus by design peak, not installed sum
- **drawing**: draw switch-to-light links at right angles

### Fix

- **viewer**: accept the shown group set on Next in the wizard
- **electrical**: narrow chase holds only one conduit

## v0.4.3 (2026-11-10)

### Fix

- **deploy**: bump @types/node so npm ci resolves vite 8 peers

## v0.4.2 (2026-11-10)

### Feat

- **electrical,viewer**: add the work scope next to the estimate
- **electrical,viewer**: add three-phase panel and master switch
- **viewer**: move variant choice into the setup wizard
- **viewer**: add system views, click selection and reserve page
- **electrical,service**: add wiring options and the wizard API
- **cli**: split cli.py into a package, guard serve with login
- **service**: check access in the service API, add a task queue
- **electrical,viewer**: add panel device stickers and a PDF to print
- **service**: keep only the last builds of a project in storage

### Fix

- **deploy**: send server.py scripts as one argument, not through stdin
- **service,deploy**: answer 404 for lost build files, warn without volume

### Refactor

- **service**: drop the POST /variant endpoint in favour of /wizard
- **viewer**: split PanelView into painter and parts
- **drawing**: split plumbing.py into pipe_paths and plumbing_legend

## v0.4.1 (2026-11-04)

### Feat

- **deploy**: add flow.py ship, release --increment and scripts/server.py
- **drawing,viewer**: add cable layers by purpose, protection and route
- **viewer**: show a question's object on the drawing

### Fix

- **deploy**: make cz bump tags annotated so --follow-tags pushes them
- **viewer**: show the legend title in the project language
- **electrical**: ask panel questions in the project language

### Refactor

- **service**: split long API route functions by topic
- **plumbing**: split network.py into focused modules
- **core**: split pipeline.py into the pipeline package

## v0.4.0 (2026-11-04)

### Feat

- **service**: fill blank projects on import, add project build
- **viewer**: answer questions right in the question card
- **core,service**: save viewer answers to answers.yaml

## v0.3.0 (2026-11-03)

### Feat

- **deploy,service**: deploy on the database with a one-time seed import
- **viewer**: link admin project page to the viewer by id
- **service,db**: make project slug unique per studio
- **viewer,service**: key viewer projects by id instead of name
- **service,db**: serve the viewer API from the database
- **service,db**: sync a project folder with the database
- **service,db**: build a project from the database into object storage
- **service,db**: keep all model files and add object storage by key
- **admin,deploy**: add the platform admin front at /admin/
- **service,db**: return state words and event names from the admin API
- **service,db**: add platform admin API for the superuser
- **service,db**: keep each studio's projects and prices in its own folder
- **service,db**: enforce one workspace per person and query visible projects
- **viewer**: move studio price list into studio settings

### Fix

- **deploy**: exit non-zero when view or Caddy stops
- **core**: reject non-dict wiring edits with a field error
- **deploy**: keep server studio prices and profile on redeploy

## v0.2.0 (2026-11-03)

### Feat

- **electrical,viewer**: add market spread of work prices
- **electrical,plumbing,viewer**: split estimate works into rough and finish
- **electrical,viewer**: limit wiring variants to project routes
- **drawing**: draw switch-to-light links as straight segments
- **viewer**: zoom in one step on double click, fit at the last step
- **viewer,service**: show app version and alpha stage, brand as Shtroba
