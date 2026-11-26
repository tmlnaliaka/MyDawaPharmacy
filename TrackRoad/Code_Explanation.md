# TrackRoad Codebase Explanation

This document provides a breakdown of each file in the TrackRoad web application and explains what the code is doing. This is useful for understanding the mechanics behind the interface and server.

## 1. `index.html` (Landing & Login Page)
- **Purpose**: This is the homepage. It introduces the application to new users and provides the interface for logging in or signing up.
- **Key Features**:
  - Contains the main hero section with a brief explanation of how the crowdsourcing works.
  - Uses a hidden modal (`#authOverlay`) for authentication. This modal is toggled visible when the user clicks "Sign In".
  - The modal has two views (Login and Register), which are toggled by adding/removing the CSS class `.hidden` using JavaScript.
  - Imports the Phosphor Icons library via CDN in the `<head>` to display scalable vector icons instead of default text emojis.

## 2. `dashboard.html` (Main Application Interface)
- **Purpose**: The core hub where authenticated users can view live traffic status, chat, and submit new reports.
- **Key Features**:
  - **Left Sidebar Structure**: Contains a search input and filter buttons. Below that is an empty `div` (`#stageList`) that is populated dynamically by JavaScript.
  - **Main Content Area**: Starts with an empty state. When a user clicks a stage, the content area displays tabs for Overview, Activity, Comments, and Chart.
  - **Right Sidebar**: Contains static HTML containers that are dynamically filled with top reporters (Leaderboard) and recent platform-wide events (Activity Feed).
  - **Modals**: Houses the structured HTML for popup windows:
    - The Report Modal (for submitting sightings).
    - The Admin Modal (for viewing/deleting users).

## 3. `style.css` (Stylesheet)
- **Purpose**: Manages all the visual elements, theming, layout, and animations for the application.
- **Key Features**:
  - **CSS Variables (`:root`)**: Stores color values (like `--yellow`, `--border`, `--navy`) at the top of the file. This makes it easy to maintain a consistent light theme.
  - **Flexbox and Grid Layouts**: Uses modern CSS layout techniques (`display: flex` and `display: grid`) to align sidebars side-by-side with the main content and to create responsive internal grids for the vehicle cards.
  - **CSS Animations**: Includes `@keyframes` rules (like `fadeUp` and `fadeRight`) that are applied to elements to make them slide and fade in smoothly when the dashboard loads or when a user clicks a tab.
  - **Media Queries**: The `@media` rules at the bottom ensure the site is responsive. On smaller screens, it hides the sidebars and stacks the layout vertically.

## 4. `script.js` (Frontend Interactive Logic)
- **Purpose**: The brain of the frontend. It fetches data, handles clicks, submits forms, and updates the HTML live.
- **Key Features**:
  - **Fetch API (`fetch`)**: Functions like `doLogin()`, `loadStages()`, and `submitReport()` use standard browser HTTP requests to communicate with the Node.js backend to get or post JSON data.
  - **DOM Manipulation**: Functions heavily manipulate the documented object model, using `.innerHTML` and `.textContent` to inject data into the page (e.g., rendering the stage list loops through an array and creates HTML strings).
  - **State Management**: Uses variables like `selStageId` to remember which stage the user is currently viewing, and `localStorage` to save the user's login session so they stay logged in upon refresh.
  - **Date Formatting**: The `getTimeSince()` function uses standard JavaScript `Date` concepts to calculate milliseconds between the current time and an event's timestamp, formatting it into a readable "X minutes ago" format.
  - **Canvas API**: The `drawChart()` function directly utilizes the `<canvas>` element's 2D context to draw rectangles and text for a bar chart without relying on bulky external visualization libraries.

## 5. `server.js` (Node.js Backend)
- **Purpose**: A minimalist web server that handles routing, static file serving, and the backend API logic.
- **Key Features**:
  - **Core Node Modules**: Built entirely without external framework dependencies like Express. It uses native `http`, `fs` (file system), and `url` modules.
  - **Static File Routing**: The server checks if an incoming URL requests a file (like `.html` or `.css`). It reads the file from the hard drive and streams it to the browser.
  - **API Endpoints**: Uses an `if/else` block based on the URL starting with `/api/` to process application data instead of files.
  - **JSON Storage**: Acts as a simple database by parsing and stringifying data to and from physical `.json` files in the `data/` directory. For example, when a new user registers, it reads `data/users.json`, pushes the new user, and writes it back.
