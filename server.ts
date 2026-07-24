import express from 'express'
import { Metadata } from './hsr-optimizer/src/lib/state/metadataInitializer'
import { fetchEnkaData, calculateCharacterStats, calculateCustomCharacterStats } from './utils'

const app = express()
app.use(express.json())

app.get('/', async (req, res) => {
    return res.send("Server is running!")
})

app.head('/', async (req, res) => {
    return res.send("Server is running!")
})

app.post('/get_custom_cals', async (req, res) => {
    try {
        const uid = req.body.uid
        const slot = parseInt(req.body.slot, 10)
        const performBenchmark = req.body.benchmark !== undefined ? !!req.body.benchmark : true
        const teammates = req.body.teammates

        if (!uid) {
            return res.status(400).json({ error: 'UID is required' })
        }

        if (isNaN(slot) || slot < 0 || slot > 7) {
            return res.status(400).json({ error: 'Invalid slot number. Must be between 0 and 7' })
        }

        if (!Array.isArray(teammates) || teammates.length !== 3) {
            return res.status(400).json({ error: 'teammates must be an array of exactly 3 entries' })
        }

        const enkaData = await fetchEnkaData(uid)
        const result = await calculateCustomCharacterStats(enkaData, slot, teammates, performBenchmark)

        res.json(result)
    } catch (e: any) {
        console.error(e)
        res.status(500).json({ error: e.message || 'Internal server error' })
    }
})

app.post('/getcals', async (req, res) => {
    try {
        const uid = req.body.uid;
        const slot = parseInt(req.body.slot, 10);
        const performBenchmark = req.body.benchmark !== undefined ? !!req.body.benchmark : true;

        if (!uid) {
            return res.status(400).json({ error: "UID is required" });
        }

        if (isNaN(slot) || slot < 0 || slot > 7) {
            return res.status(400).json({ error: "Invalid slot number. Must be between 0 and 7" });
        }

        const enkaData = await fetchEnkaData(uid);
        
        // Calculate stats
        const result = await calculateCharacterStats(enkaData, slot, performBenchmark);
        
        res.json(result);
    } catch (e: any) {
        console.error(e);
        res.status(500).json({ error: e.message || "Internal server error" });
    }
})

async function initializeServer() {
    console.log("Loading HSR Optimizer Metadata...")
    Metadata.initialize()
    
    console.log("Metadata loaded successfully.")
    
    const PORT = process.env.PORT || 3000
    app.listen(PORT, () => {
        console.log(`Server is running on port ${PORT}`)
    })
}

initializeServer().catch(err => {
    console.error("Failed to initialize server:", err)
    process.exit(1)
})
